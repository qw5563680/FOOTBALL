"""Freeze both teams' last ten games and the match context at one pre-kickoff cutoff."""

from collections import defaultdict
from datetime import timedelta
from statistics import fmean

from zucai.prematch.schema import (
    CONTEXT,
    METRICS,
    PERCENT,
    SIDES,
    cell,
    fixture,
    physical,
    sha,
    stamp,
)
from zucai.sources.apif_stats import instant


def query(kind, game, subject=None):
    request = {"version": 1, "kind": kind, "identity": fixture(game)}
    if subject:
        request["subject"] = subject
    return request


def _merge_games(local, found, cutoff):
    games = {physical(row): dict(row) for row in local}
    conflicts = set()
    for row in found:
        if instant(row["kickoff_utc"]) >= cutoff:
            continue
        identity = physical(row)
        nearby = next(
            (
                g
                for k, g in games.items()
                if k[:3] == identity[:3]
                and k != identity
                and abs(instant(k[3]) - instant(identity[3])) <= timedelta(hours=3)
            ),
            None,
        )
        if nearby:
            nearby.update(goals=None, half=None, score_status="ambiguous_kickoff")
            continue
        if identity in games:
            previous = games[identity]
            if previous["score_status"] == "ambiguous_kickoff":
                continue
            evidence = {key: row[key] for key in ("url", "quote", "published_utc", "captured_utc")}
            if previous["goals"] != row["goals"] or identity in conflicts:
                previous.update(goals=None, score_status="conflict")
                previous.pop("score_web_evidence", None)
                conflicts.add(identity)
            else:
                previous["score_web_evidence"] = evidence
            if row.get("half") is not None and not previous.get("half_conflict"):
                if previous["half"] is None or previous["half"] == row["half"]:
                    if previous["half"] is None:
                        previous["half_from_web"] = True
                    previous.update(half=row["half"], half_web_evidence=evidence)
                else:
                    previous.update(half=None, half_conflict=True)
                    previous.pop("half_from_web", None)
                    previous.pop("half_web_evidence", None)
            if row.get("venue"):
                previous["venue"] = row["venue"]
        else:
            games[identity] = dict(row)
    return sorted(
        games.values(), key=lambda r: (instant(r["kickoff_utc"]), r["match_id"]), reverse=True
    )[:10]


def _add_web(cells, rows, kind):
    alternatives = defaultdict(list)
    for row in rows:
        for side in SIDES if kind == "stats" else (row["side"],):
            value = row[side] if kind == "stats" else row["value"]
            alternatives[side, row["key"]].append(
                cell(
                    value,
                    row["provider"],
                    url=row["url"],
                    published_utc=row["published_utc"],
                    captured_utc=row["captured_utc"],
                    quote=row["quote"],
                )
            )
    conflicts = []
    for (side, key), values in alternatives.items():
        previous = cells[side][key]
        unique = {r["value"] for r in values}
        if previous is not None:
            unique.add(previous["value"])
        if len(unique) > 1:
            conflicts.append(dict(side=side, key=key, archived=previous, web=values))
        elif previous is None:
            other = "away" if side == "home" else "home"
            partner = cells[other][key] if kind == "stats" else None
            # Both sides of technical measures must refer to the same underlying provider.
            compatible = [
                v for v in values if partner is None or partner["provider"] == v["provider"]
            ]
            if compatible:
                cells[side][key] = compatible[0]
        else:
            confirmation = next(
                (v for v in values if kind == "context" or v["provider"] == previous["provider"]),
                None,
            )
            if confirmation is not None:
                previous["web_confirmation"] = confirmation
    return conflicts


def assemble(history, collector, target, at, *, live=False):
    deadline = instant(target["kickoff_utc"])
    searches = {}

    def search(kind, game, team=None):
        q = query(kind, game, team)
        row = collector.get(q, cutoff=at, live=live, kickoff=deadline)
        searches[sha(q)] = {
            "kind": kind,
            "match_id": game["match_id"],
            "status": row["status"],
            "captured_utc": row.get("captured_utc"),
            "rejections": row.get("rejections", []),
        }
        return row["facts"]

    context = history.context(target, at)
    claims = search("context", target)
    players = [claim for claim in claims if claim["key"] == "player"]
    notes = [claim for claim in claims if claim["key"] == "note"]
    context_conflicts = _add_web(context, (c for c in claims if c["key"] in CONTEXT), "context")
    recent = {}
    shared = {}
    for side in SIDES:
        team = target[side]
        found = search("recent", target, team)
        games = _merge_games(history.recent(team, at), found, at)
        recent[side] = [g["match_id"] for g in games]
        for game in games:
            shared.setdefault(game["match_id"], game)
    for game in shared.values():
        stats = history.stats(game, at)
        game["statistics"] = stats
        if game["score_status"] != "ambiguous_kickoff" and any(
            v is None for side in SIDES for v in stats[side].values()
        ):
            game["conflicts"] = _add_web(stats, search("stats", game), "stats")
    return dict(
        schema=1,
        target=fixture(target),
        cutoff_utc=stamp(at),
        context=context,
        context_conflicts=context_conflicts,
        players=players,
        notes=notes,
        recent=recent,
        games=shared,
        searches=searches,
    )


def team_features(packet, side):
    team = packet["target"][side]
    games = [packet["games"][i] for i in packet["recent"][side]]
    samples = defaultdict(list)
    web_counts = defaultdict(int)
    fractions = defaultdict(list)

    def add(key, value, web=False):
        if value is not None:
            samples[key].append(value)
            web_counts[key] += bool(web)

    for game in games:
        idx = 0 if game["home"] == team else 1
        for position, direction in ((idx, "for"), (1 - idx, "against")):
            stats = game["statistics"][SIDES[position]]
            for period, score in (("goals", game["goals"]), ("half_goals", game["half"])):
                if score is not None:
                    observed_online = game.get("url") or (
                        period == "half_goals" and game.get("half_from_web")
                    )
                    add(f"{direction}.{period}", score[position], observed_online)
            for rate, numerator, denominator in (
                ("pass_accuracy", "passes_accurate", "passes"),
                ("dribble_accuracy", "dribbles_won", "dribbles"),
                ("tackle_accuracy", "tackles_won", "tackles"),
            ):
                success, tries = stats[numerator], stats[denominator]
                if (
                    success
                    and tries
                    and success["provider"] == tries["provider"]
                    and 0 <= success["value"] <= tries["value"]
                ):
                    fractions[f"{direction}.{rate}.{tries['provider']}"].append(
                        (
                            success["value"],
                            tries["value"],
                            any(m.get("url") for m in (success, tries)),
                        )
                    )
            for key in METRICS:
                measurement = stats[key]
                if measurement is not None:
                    name = key + ("_mean_reported_pct" if key in PERCENT else "")
                    add(
                        f"{direction}.{name}.{measurement['provider']}",
                        measurement["value"],
                        measurement.get("url"),
                    )
    if games and games[0]["score_status"] != "ambiguous_kickoff":
        rest = instant(packet["target"]["kickoff_utc"]) - instant(games[0]["kickoff_utc"])
        add(
            "kickoff_interval_days",
            rest.total_seconds() / 86400,
            games[0].get("url"),
        )
    for key in CONTEXT:
        value = packet["context"][side][key]
        if value is not None:
            add(f"context.{key}", value["value"], value.get("url"))
    statuses = defaultdict(set)
    evidence = defaultdict(set)
    for person in packet.get("players", []):
        if person["side"] == side:
            identity = person["player"].casefold()
            statuses[identity].add(person["state"])
    for person in packet.get("players", []):
        if person["side"] != side:
            continue
        identity = person["player"].casefold()
        if len(statuses[identity]) != 1:
            continue
        evidence["reported_players." + person["state"]].add(identity)
        if person["position"]:
            evidence["reported_players." + person["state"] + "." + person["position"]].add(identity)
    for key, names in evidence.items():
        add(key, len(names), True)
    output = {
        key: {"value": fmean(vals), "n": len(vals), "web_n": web_counts[key]}
        for key, vals in sorted(samples.items())
    }
    for key, pairs in fractions.items():
        total = sum(v[1] for v in pairs)
        if total > 0:
            output[key] = {
                "value": 100 * sum(v[0] for v in pairs) / total,
                "n": len(pairs),
                "web_n": sum(bool(v[2]) for v in pairs),
            }
            # Use the count-weighted success rate when the denominators are available.
            output.pop(key.replace("_accuracy.", "_accuracy_mean_reported_pct."), None)
    return output


def model_inputs(packet, *, with_evidence=False):
    teams = {s: team_features(packet, s) for s in SIDES}
    return [
        {
            f"{role}/{key}": v if with_evidence else v["value"]
            for role, group in (("team", s), ("opponent", other))
            for key, v in teams[group].items()
        }
        for s, other in (("home", "away"), ("away", "home"))
    ]
