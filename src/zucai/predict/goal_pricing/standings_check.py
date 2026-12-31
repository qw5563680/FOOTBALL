"""Read-only reconciliation of the model's league tables with provider standings."""

import json
import re
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta

from zucai.predict.base import utc
from zucai.predict.goal_pricing.league_standings import ZONES_PATH
from zucai.predict.seasons import season_bounds

EXCEPTIONS = ZONES_PATH.with_name("standings_exceptions.json")
SAME = "一样"
POINTS = "只差积分"
GOALS = "进失球也差"
WRONG = "官方表不是这一季的"
STOPPED = "咱们的表停了"
ISSUES = {POINTS, GOALS, WRONG}
BAD_ROWS = "官方的表自己有错"
BAD_SEASON = "官方给的不是这一季的表"
FIELDS = ("played", "points", "goals_for", "goals_against")


def read_exceptions(path=EXCEPTIONS):
    doc = json.loads(path.read_bytes())
    if doc.get("version") != 1 or not isinstance(doc.get("exceptions"), list):
        raise ValueError("积分榜已查清名单格式有误")
    seen = set()
    for item in doc["exceptions"]:
        key = item["league"], item["season"]
        ids = item["team_ids"]
        evidence = item["evidence"]
        if (
            key in seen
            or item["kind"] not in (BAD_ROWS, BAD_SEASON)
            or not isinstance(ids, list)
            or any(type(t) is not int or t <= 0 for t in ids)
            or len(set(ids)) != len(ids)
            or bool(ids) != (item["kind"] == BAD_ROWS)
            or not isinstance(evidence, list)
            or not evidence
            or any(not isinstance(s, str) or not s.strip() for s in (*key, item["note"], *evidence))
        ):
            raise ValueError("积分榜已查清名单重复、种类不符或缺少说明、出处")
        seen.add(key)
    return doc["exceptions"]


def club_labels(db):
    """A provider ID is only a label, never a way to force a pairing."""
    names = {}
    owners = defaultdict(set)
    for team, name, aliases in db.execute("SELECT id,name,aliases FROM teams"):
        names[team] = name
        for alias in json.loads(aliases or "[]"):
            if m := re.fullmatch(r"apif:(?:([^:]+):)?team:(\d+)", alias):
                owners[m[1], int(m[2])].add(team)
    return names, {key: names[next(iter(ids))] for key, ids in owners.items() if len(ids) == 1}


def fetched_at(row, header):
    # The original probe predates the weekly header. RawStore dates its ZIP members in UTC.
    if stamp := row.get("fetched_utc"):
        return utc(stamp)
    if m := re.search(r"(\d{4}-\d\d-\d\d)/standings_(\d{12})Z_", row.get("member", "")):
        return utc(datetime.strptime(m[1] + m[2], "%Y-%m-%d%H%M%S%f").replace(tzinfo=UTC))
    return utc(header["fetched_utc"])


def _best(page):
    best = {}
    for table in page["tables"]:
        for row in table["teams"]:
            t = row["team_id"]
            if t not in best or row["played"] > best[t]["played"]:
                best[t] = row
    return list(best.values())


def _revision(page):
    updated = max((str(r.get("update") or "") for r in _best(page)), default="")
    return updated, utc(page["fetched_utc"])


def read_pages(paths, *, overlay=False):
    """Offline checks prefer the latest provider update. The weekly job owns its seasons."""
    selected = {}
    for path in paths:
        doc = json.loads(path.read_bytes())
        for row in doc["seasons"]:
            key = row["league"], row["season"]
            if row.get("outcome") in {"failed", "pending"}:
                if not overlay and key in selected:
                    continue
                stamp = doc.get("fetched_utc")
            else:
                stamp = fetched_at(row, doc).isoformat()
            page = dict(row, fetched_utc=stamp)
            if (
                overlay
                or key not in selected
                or selected[key].get("outcome") in {"failed", "pending"}
                or _revision(page) > _revision(selected[key])
            ):
                selected[key] = page
    return list(selected.values())


def _line(row):
    return tuple(row[k] for k in FIELDS)


def _values(club):
    return club.played, club.points, club.scored, club.conceded


def _unmatched(official, latest, snapshots):
    left = list(official)
    ours = {}
    for club in latest:
        hit = next((r for r in left if _line(r) == _values(club)), None)
        if hit is None:
            ours[club.team] = _values(club)
        else:
            left.remove(hit)

    # A club may have several plausible older rows, but can only cancel one.
    # Reassign a previous match when that is the only way to fit another team.
    candidates = defaultdict(set)
    for table in snapshots:
        for club in table or ():
            if club.team in ours:
                candidates[club.team].add(_values(club))
    assigned = {}

    def match(index, seen):
        for team in ours:
            if team in seen or _line(left[index]) not in candidates[team]:
                continue
            seen.add(team)
            if team not in assigned or match(assigned[team], seen):
                assigned[team] = index
                return True
        return False

    residual = [row for i, row in enumerate(left) if not match(i, set())]
    return residual, {t: v for t, v in ours.items() if t not in assigned}


def _waiting(rows, previous, at, history):
    """Keep the first missing scores until they appear, not just a count or a team ID."""
    old = {r["team_id"]: r for r in (previous or {}).get("waiting", [])}
    history = [(stamp, table) for (stamp, _), table in history if stamp <= at]
    waiting = []
    for row in rows:
        prior = old.get(row["team_id"])
        # A result collected late keeps the clock of its match. Once here, it already stands
        # in the table that was in force at the first sighting, so start from that one.
        start = prior and sum(stamp <= utc(prior["first_utc"]) for stamp, _ in history) - 1
        if prior and not any(
            _values(c) == _line(prior)
            for _, table in history[max(0, start) :]
            if table
            for c in table
        ):
            waiting.append(prior)
        else:
            waiting.append(dict(row, first_utc=at.isoformat()))
    return waiting


def _score(row):
    return row["played"], row["goals_for"], row["goals_against"]


def _in_season(updated, start, end):
    if not isinstance(updated, str):
        return False
    try:
        stamp = utc(updated + "T00:00Z" if len(updated) == 10 else updated)
    except ValueError:
        return False
    return start <= stamp < end


def _outcome(result, page, tables, names, labels, previous):
    key = page["league"], page["season"]
    if page.get("outcome") in ("pending", "failed"):
        result["reason"] = page["reason"]
        if previous and previous.get("waiting"):
            result["waiting"] = previous["waiting"]
        return "未取到"
    official = _best(page)
    stamps, states = tables._checkpoints.get(key, ([], []))
    if tables.cutoff is not None:
        stop = bisect_left(stamps, (tables.cutoff, 1))
        stamps, states = stamps[:stop], states[:stop]
    latest = states[-1] if states else None
    most = max(tables.played.get(key, {}).values(), default=0)
    if not any(r["played"] for r in official) and not latest and not most:
        return "还没开踢"
    start, end = season_bounds(key[1], key[0])
    expected = tables.zones[key].teams
    invalid = [t["team_id"] for t in official if not _in_season(t.get("update"), start, end)]
    if len(official) != expected or invalid:
        result["reason"] = (
            f"官方 {len(official)} 队，配置 {expected} 队，更新日期不在季内的编号 {invalid}"
        )
        return WRONG
    if not latest:
        return STOPPED if any(states) or most >= 3 else "还没成表"

    at = utc(page["fetched_utc"])
    low = bisect_left(stamps, (at - timedelta(days=7), 0))
    high = bisect_left(stamps, (at, 2))
    residual, local = _unmatched(official, latest, states[max(0, low - 1) : high])
    if not residual:
        return SAME
    for row in residual:
        tid = row["team_id"]
        result["official"].append(
            dict(
                team_id=tid,
                name=row["name"],
                local_name=labels.get((key[0], tid), labels.get((None, tid), "没认出")),
                **{k: row[k] for k in FIELDS},
            )
        )
    for tid, values in local.items():
        result["ours"].append(
            dict(
                team_id=tid, name=names.get(tid, "没认出"), **dict(zip(FIELDS, values, strict=True))
            )
        )
    for rows in (result["official"], result["ours"]):
        rows.sort(key=lambda r: (_score(r), r["points"], r["team_id"]))
    if list(map(_score, result["official"])) == list(map(_score, result["ours"])):
        result["point_differences"] = [
            r["points"] - s["points"]
            for r, s in zip(result["official"], result["ours"], strict=True)
        ]
        return POINTS
    more = (sum(r["played"] for r in official) - sum(c.played for c in latest)) / 2
    if more > 0:
        waiting = _waiting(result["official"], previous, at, list(zip(stamps, states, strict=True)))
        result["waiting"] = waiting
        if all(at - utc(r["first_utc"]) < timedelta(days=6) for r in waiting):
            return f"官方多 {more:g} 场，等下周"
    return GOALS


def compare_season(page, tables, names, labels, *, previous=None, exception=None):
    result = dict(
        league=page["league"],
        season=page["season"],
        fetched_utc=page["fetched_utc"],
        official=[],
        ours=[],
    )
    outcome = _outcome(result, page, tables, names, labels, previous)
    result["outcome"] = outcome
    if exception and (
        outcome == WRONG
        and exception["kind"] == BAD_SEASON
        or outcome in (POINTS, GOALS)
        and exception["kind"] == BAD_ROWS
        and {r["team_id"] for r in result["official"]} <= set(exception["team_ids"])
    ):
        result.update(outcome="已查清", original_outcome=outcome, exception=exception)
    return result


def indexed(items):
    return {(item["league"], item["season"]): item for item in items}


def compare_all(pages, tables, names, labels, *, exceptions, previous=()):
    rules = indexed(exceptions)
    prior = indexed(previous)
    rows = []
    unused = []
    for key, page in sorted(indexed(pages).items()):
        row = compare_season(
            page, tables, names, labels, previous=prior.get(key), exception=rules.get(key)
        )
        rows.append(row)
        if key in rules and "exception" not in row and row["outcome"] != "未取到":
            unused.append(rules[key])
    counts = Counter(r["outcome"] for r in rows)
    return dict(
        seasons=rows,
        counts=dict(counts),
        unused=unused,
        problems=sum(counts[k] for k in ISSUES) + len(unused),
    )
