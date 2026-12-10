"""Read the candidate API-Football fixtures?ids envelope without importing it."""

from collections import Counter

from zucai.sources.apif_stats import envelope, identifier
from zucai.stats_scope import DETAILS

MAX_FIXTURES = 20
FINISHED = frozenset({"FT", "AET", "PEN"})
DIRECT_UNKNOWN_PERIOD = frozenset({"ABD", "AWD", "WO", "INT", "SUSP", "CANC"})


def batch_parameters(fixture_ids):
    ids = tuple(
        identifier(int(value))
        if isinstance(value, str) and value.isascii() and value.isdecimal() and value[0] != "0"
        else identifier(value)
        for value in fixture_ids
    )
    if not 1 <= len(ids) <= MAX_FIXTURES or len(ids) != len(set(ids)):
        raise ValueError("fixtures?ids 需要 1–20 个不重复的正整数比赛编号")
    return {"ids": "-".join(map(str, ids))}


def unpack_batch(raw, fixture_ids, *, direct_fixture_ids=()):
    """Return unique requested finished members and reasons for unmatched observations."""
    parameters = batch_parameters(fixture_ids)
    requested = parameters["ids"].split("-")
    members, problems = {}, {}
    seen = Counter()
    unexpected = []
    for row in envelope(raw, "fixtures", parameters):
        info = row.get("fixture")
        try:
            key = str(identifier(info["id"]))
        except (KeyError, TypeError, ValueError):
            unexpected.append(None)
            continue
        if key not in requested:
            unexpected.append(key)
            continue
        seen[key] += 1
        status = info.get("status")
        short = status.get("short") if isinstance(status, dict) else None
        if isinstance(short, str) and (
            short in FINISHED or (key in direct_fixture_ids and short in DIRECT_UNKNOWN_PERIOD)
        ):
            members[key] = row
        else:
            problems[key] = "返回比赛状态不是已完赛"
    for key in requested:
        if seen[key] > 1:
            problems[key] = "返回比赛编号重复"
        elif not seen[key]:
            problems[key] = "返回缺少该比赛编号"
        if key in problems:
            members.pop(key, None)
    return members, problems, unexpected


def split_block(member, fixture_id, endpoint):
    """Return (outcome, wrapped single-endpoint response or None, outer row count)."""
    if endpoint not in DETAILS:
        raise ValueError("不支持的批量技术端点")
    try:
        if str(identifier(member["fixture"]["id"])) != str(fixture_id):
            return "mismatch", None, None
    except (KeyError, TypeError, ValueError):
        return "mismatch", None, None
    if endpoint not in member:
        return "missing", None, None
    rows = member[endpoint]
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        return "invalid", None, None
    return (
        "ok" if rows else "empty",
        dict(
            get=f"fixtures/{endpoint}",
            parameters={"fixture": str(fixture_id)},
            errors=[],
            results=len(rows),
            paging=dict(current=1, total=1),
            response=rows,
        ),
        len(rows),
    )
