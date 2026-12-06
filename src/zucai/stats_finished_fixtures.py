"""Validate an archived batch member against the existing bound fixture before ingest."""

import json

from zucai.fixture_batch import batch_parameters, split_block, unpack_batch
from zucai.sources.api_common import LocalValidationError
from zucai.sources.apif_stats import fixture_identity, instant
from zucai.stats_scope import DETAILS
from zucai.stats_storage import load_raw, read_audit


def read_batch(path, fixture_ids, location):
    raw, provenance = load_raw(
        path, endpoint="fixtures", parameters=batch_parameters(fixture_ids), location=location
    )
    try:
        members, problems, unexpected = unpack_batch(raw, fixture_ids)
    except (ValueError, TypeError) as exc:
        raise LocalValidationError("批量回答外层结构或请求范围无效") from exc
    if unexpected:
        raise LocalValidationError("批量回答包含未请求或无编号的比赛")
    return members, problems, provenance


def endpoint_view(member, fixture_id, endpoint, context, provenance):
    identity = fixture_identity(member)
    expected = fixture_identity(context)
    if context.get("direct"):
        # The original direct technical path deliberately retains unknown period.
        # A finished batch member verifies eligibility to run, not the stored period.
        identity["status"] = expected["status"]
    if identity != expected or identity["provider_fixture_id"] != fixture_id:
        raise LocalValidationError("批量回答的比赛编号、状态、开球或主客联赛季与已存记录不符")
    outcome, payload, _ = split_block(member, fixture_id, endpoint)
    metadata = dict(
        provenance, raw_location=f"{provenance['raw_location']}?fixture={fixture_id}/{endpoint}"
    )
    if outcome == "missing":
        payload = dict(
            get=f"fixtures/{endpoint}",
            parameters={"fixture": fixture_id},
            errors=[],
            results=0,
            paging={"current": 1, "total": 1},
            response=[],
        )
    if payload is None:
        raise LocalValidationError(f"批量回答的 {endpoint} 区块结构无效")
    return json.dumps(payload).encode(), metadata, outcome


def saved_endpoint_observations(audit, now):
    """Find validated endpoint receipts predating the cutoff, including manual imports."""
    observations = {}
    for row in read_audit(audit):
        if row["endpoint"] not in DETAILS or row["outcome"] != "ingested" or row["record_key"]:
            continue
        detail = json.loads(row["detail"])
        if detail.get("rejected") or not detail.get("valid_keys"):
            continue
        stamp = instant(row["captured_utc"])
        if stamp <= now:
            key = (row["provider_fixture_id"], row["endpoint"])
            observations[key] = max(observations.get(key, stamp), stamp)
    return observations


def already_observed(item, observations):
    stamp = observations.get((item["fixture_id"], item["endpoint"]))
    return stamp is not None and stamp >= instant(item["kickoff_utc"])
