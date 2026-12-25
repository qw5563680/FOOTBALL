"""Validate an archived batch member against the existing bound fixture before ingest."""

import json
import re
from collections import Counter

from zucai.fixture_batch import FINISHED, batch_parameters, split_block, unpack_batch
from zucai.sources.api_common import LocalValidationError
from zucai.sources.apif_stats import fixture_identity, instant
from zucai.stats_audit import iter_audit
from zucai.stats_scope import DETAILS
from zucai.stats_storage import load_raw


def read_batch(path, fixture_ids, location, *, direct_fixture_ids=()):
    raw, provenance = load_raw(
        path, endpoint="fixtures", parameters=batch_parameters(fixture_ids), location=location
    )
    try:
        members, problems, unexpected = unpack_batch(
            raw, fixture_ids, direct_fixture_ids=direct_fixture_ids
        )
    except (ValueError, TypeError) as exc:
        raise LocalValidationError("批量回答外层结构或请求范围无效") from exc
    if unexpected:
        raise LocalValidationError("批量回答包含未请求或无编号的比赛")
    return members, problems, provenance


def _single_substitution_details(events):
    """Match the standalone endpoint's per-team numbers without changing event order."""
    numbered = []
    by_team = Counter()
    for event in events:
        team = event.get("team")
        if event.get("type") == "subst" and isinstance(team, dict) and type(team.get("id")) is int:
            team_id = team["id"]
            by_team[team_id] += 1
            detail = event.get("detail")
            if isinstance(detail, str) and re.fullmatch(r"Substitution [1-9][0-9]*", detail):
                event = dict(event, detail=f"Substitution {by_team[team_id]}")
        numbered.append(event)
    return numbered


def batch_fixture_context(member, fixture_id, context, *, linked_finished=False):
    """Bind a verified batch member to the indexed or retained fixture identity."""
    identity = fixture_identity(member)
    expected = fixture_identity(context)
    direct = context.get("direct")
    trusted_status = (direct and isinstance(identity["status"], str) and identity["status"]) or (
        linked_finished and expected["status"] not in FINISHED and identity["status"] in FINISHED
    )
    if trusted_status:
        expected["status"] = identity["status"]
    if identity != expected or identity["provider_fixture_id"] != fixture_id:
        raise LocalValidationError("批量回答的比赛编号、状态、开球或主客联赛季与已存记录不符")
    if trusted_status:
        return dict(context, fixture=dict(context["fixture"], status={"short": identity["status"]}))
    return context


def endpoint_view(member, fixture_id, endpoint, context, provenance, *, linked_finished=False):
    context = batch_fixture_context(member, fixture_id, context, linked_finished=linked_finished)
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
    if endpoint == "events" and outcome == "ok":
        payload["response"] = _single_substitution_details(payload["response"])
    return json.dumps(payload).encode(), metadata, outcome, context


def saved_endpoint_observations(audit, now, *, rejected_rows=None):
    """Keep clean observations unless a later receipt blocks this fixture/endpoint."""
    observations, latest = {}, {}
    for row in iter_audit(audit):
        if row["endpoint"] not in DETAILS:
            continue
        refused = row["outcome"] == "rejected" and row["reason"] != "解析拒绝"
        if not refused and row["outcome"] != "ingested":
            continue
        stamp = instant(row["captured_utc"])
        if stamp > now:
            continue
        key = (row["provider_fixture_id"], row["endpoint"])
        detail = {} if refused else json.loads(row["detail"])
        blocked = bool(detail.get("rejected"))
        if not row["record_key"] and not blocked and detail.get("valid_keys"):
            observations[key] = max(observations.get(key, stamp), stamp)
        # Captures and partial receipts count for recency only. Audit order breaks ties.
        if key not in latest or stamp >= latest[key][0]:
            latest[key] = stamp, refused, blocked

    for key, (_, refused, blocked) in latest.items():
        if refused or blocked:
            observations.pop(key, None)
        if blocked and rejected_rows is not None:
            rejected_rows.add(key)
    return observations


def already_observed(item, observations):
    stamp = observations.get((item["fixture_id"], item["endpoint"]))
    return stamp is not None and stamp >= instant(item["kickoff_utc"])
