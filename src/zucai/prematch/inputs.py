"""Freeze both teams' last ten games and the match context at one pre-kickoff cutoff."""

from collections import defaultdict
from datetime import timedelta
from statistics import fmean

from zucai.prematch.schema import (
    CONTEXT,
    METRICS,
    PERCENT,
    RATE_COMPONENTS,
    SCOPE_VERSION,
    SIDES,
    cell,
    fixture,
    league_scope,
    physical,
    senior_club,
    sha,
    stamp,
)
from zucai.prematch.web import recent_in_scope
from zucai.sources.apif_stats import instant

_SOURCE_FIELDS = (
    "url",
    "published_utc",
    "captured_utc",
    "quote",
    "source_method",
    "source_sha256",
    "source_fetched_utc",
    "supersedes_url",
    "correction_quote",
    "fixture_quote",
    "league_quote",
    "country_quote",
    "kickoff_quote",
    "raw_location",
    "provider_fixture_id",
)


def _source_evidence(row):
    return {key: row[key] for key in _SOURCE_FIELDS if key in row}


def _active_announcements(rows):
    def superseded(old):
        return (
            old.get("url")
            and old.get("published_utc")
            and any(
                new.get("supersedes_url") == old["url"]
                and instant(new["published_utc"]) > instant(old["published_utc"])
                for new in rows
            )
        )

    return [row for row in rows if not superseded(row)]


def query(kind, game, subject=None, *, team_names=None):
    request = {
        "version": SCOPE_VERSION,
        "kind": kind,
        "identity": fixture(game),
        "scope": league_scope(game["league"]),
    }
    if subject:
        request["subject"] = subject
    if team_names and any(team_names.values()):
        request["team_names"] = team_names
    return request


def _merge_details(game, row):
    for field, prefix in (("goals", "score"), ("half", "half"), ("venue", "venue")):
        value = row.get(field)
        if (
            value is None
            or game.get(prefix + "_conflict")
            or (field == "goals" and game["score_status"] == "conflict")
        ):
            continue
        previous = game.get(field)
        if previous is None or previous == value:
            game[field] = value
            evidence = _source_evidence(row)
            if row.get(field + "_quote"):
                evidence["quote"] = row[field + "_quote"]
            game[prefix + "_web_evidence"] = evidence
            if previous is None:
                game[prefix + "_from_web"] = True
        else:
            game[field] = None
            game[prefix + "_conflict"] = True
            game.pop(prefix + "_from_web", None)
            game.pop(prefix + "_web_evidence", None)
            if field == "goals":
                game["score_status"] = "conflict"
    if (
        game.get("half")
        and game.get("goals")
        and any(h > g for h, g in zip(game["half"], game["goals"], strict=True))
    ):
        game.update(half=None, half_conflict=True)
        game.pop("half_from_web", None)
        game.pop("half_web_evidence", None)


def _merge_games(local, found, cutoff, *, scope):
    league = scope["league"]
    games = {
        physical(row): dict(row, archived=dict(row), web=[])
        for row in local
        if row["league"] == league
    }
    for row in found:
        if (
            not recent_in_scope(row, scope)
            or instant(row["kickoff_utc"]) >= cutoff
            or not all(senior_club(row[side]) for side in SIDES)
        ):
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
            nearby["web"].append(row)
            nearby.update(goals=None, half=None, score_status="ambiguous_kickoff")
            continue
        if identity in games:
            previous = games[identity]
            previous["web"].append(row)
            if previous["score_status"] != "ambiguous_kickoff":
                _merge_details(previous, row)
        else:
            games[identity] = dict(row, archived=None, web=[row])
    return sorted(
        games.values(), key=lambda r: (instant(r["kickoff_utc"]), r["match_id"]), reverse=True
    )[:10]


def _add_web(cells, rows, kind, web, apif=None):
    alternatives = defaultdict(list)
    for row in rows:
        for side in SIDES if kind == "stats" else (row["side"],):
            value = row[side] if kind == "stats" else row["value"]
            if value is None:
                continue
            alternatives[side, row["key"]].append(
                cell(
                    value,
                    row["provider"],
                    period=row.get("period"),
                    **_source_evidence(row),
                )
            )
    conflicts = []
    for (side, key), values in alternatives.items():
        if apif is None:
            web[side][key] = values
        else:
            for value in values:
                source = apif if value.get("source_method") == "apif_api" else web
                source[side].setdefault(key, []).append(value)
        previous = cells[side][key]
        if kind == "context":
            active = _active_announcements(([previous] if previous is not None else []) + values)
            if previous is not None and previous not in active:
                cells[side][key] = None
                previous = None
            values = [value for value in values if value in active]
            if not values:
                continue
        unique = {r["value"] for r in values}
        if previous is not None:
            unique.add(previous["value"])
        if len(unique) > 1:
            conflict = dict(side=side, key=key, archived=previous, web=values)
            if apif is not None and key in apif[side]:
                conflict.update(apif=apif[side][key], web=web[side].get(key, []))
            conflicts.append(conflict)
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


def assemble(history, collector, target, at, *, live=False, history_plan=None, official=None):
    deadline = instant(target["kickoff_utc"])
    scope = league_scope(target["league"])
    if scope is None:
        raise ValueError("缺少已核准的联赛身份")
    searches = {}

    def search(kind, game, team=None, *, missing_fields=None, cached_only=False):
        teams = None if kind == "recent" else (game["home"], game["away"])
        q = query(kind, game, team, team_names=history.source_names(game["league"], teams))
        if missing_fields:
            q["missing_fields"] = missing_fields
        # During a targeted trial, generic facts can be reused from cache at no cost.
        paid = live and not cached_only and (history_plan is None or missing_fields is not None)
        row = collector.get(q, cutoff=at, live=paid, kickoff=deadline)
        searches[sha(q)] = {
            "kind": kind,
            "match_id": game["match_id"],
            "status": row["status"],
            "captured_utc": row.get("captured_utc"),
            "rejections": row.get("rejections", []),
        }
        return row["facts"]

    context = history.context(target, at)
    context_archived = {
        side: {k: dict(c) if c else None for k, c in context[side].items()} for side in SIDES
    }
    context_web = {side: {} for side in SIDES}
    claims = search("context", target)
    players_web = [claim for claim in claims if claim["key"] == "player"]
    player_groups = defaultdict(list)
    for player in players_web:
        player_groups[player["side"], player["player"].casefold()].append(player)
    players = [
        player for group in player_groups.values() for player in _active_announcements(group)
    ]
    notes = [claim for claim in claims if claim["key"] == "note"]
    context_conflicts = _add_web(
        context, (c for c in claims if c["key"] in CONTEXT), "context", context_web
    )
    recent = {}
    shared = {}
    found = {
        sha(row): row for side in SIDES for row in search("recent", target, target[side])
    }.values()
    for side in SIDES:
        team = target[side]
        games = _merge_games(
            history.recent(team, at, league=scope["league"]),
            (row for row in found if team in (row["home"], row["away"])),
            at,
            scope=scope,
        )
        recent[side] = [g["match_id"] for g in games]
        for game in games:
            shared.setdefault(game["match_id"], game)
    order = shared if history_plan is None else dict.fromkeys((*history_plan, *shared))
    for match_id in order:
        if match_id not in shared:
            continue
        game = shared[match_id]
        stats = history.stats(game, at)
        game["statistics"] = stats
        game["statistics_archived"] = {
            side: {
                key: dict(value) if value is not None else None
                for key, value in stats[side].items()
            }
            for side in SIDES
        }
        web = game["statistics_web"] = {side: {} for side in SIDES}
        apif = {side: {} for side in SIDES}
        if official is not None:
            game["statistics_apif"] = apif
        claims = search("stats", game) if game["score_status"] != "ambiguous_kickoff" else []
        api_facts = []
        if (
            history_plan
            and match_id in history_plan
            and game["score_status"] != "ambiguous_kickoff"
        ):
            wanted = history_plan[match_id]
            residual = wanted
            if official is not None:
                receipt = official.collect(
                    history, game, wanted, at=at, live=live, deadline=deadline
                )
                api_facts = receipt["facts"]
                searches[sha(("apif_statistics", match_id))] = {
                    "kind": "apif_statistics",
                    "match_id": match_id,
                    **{k: v for k, v in receipt.items() if k != "facts"},
                }
                filled = {
                    (row["key"], side, row["provider"])
                    for row in api_facts
                    for side in SIDES
                    if row[side] is not None
                }
                residual = [
                    item
                    for item in wanted
                    if (item["key"], item["side"], item.get("provider")) not in filled
                ]
                if residual != wanted:
                    claims = [
                        *claims,
                        *search("stats", game, missing_fields=wanted, cached_only=True),
                    ]
            if residual:
                claims = [*claims, *search("stats", game, missing_fields=residual)]
        details = game["details_web"] = [row for row in claims if row["key"] == "fixture_detail"]
        for row in details:
            _merge_details(game, row)
        stat_claims = {sha(row): row for row in (*api_facts, *claims) if row["key"] in METRICS}
        game["conflicts"] = _add_web(stats, stat_claims.values(), "stats", web, apif)
    return dict(
        schema=SCOPE_VERSION,
        scope=scope,
        target=fixture(target),
        cutoff_utc=stamp(at),
        context=context,
        context_archived=context_archived,
        context_web=context_web,
        context_conflicts=context_conflicts,
        players=players,
        players_web=players_web,
        notes=notes,
        recent=recent,
        history_shortfalls={
            side: "截止前可核实的同联赛已完赛记录不足 10 场"
            for side in SIDES
            if len(recent[side]) < 10
        },
        games=shared,
        searches=searches,
    )


def team_features(packet, side):
    team = packet["target"][side]
    games = [packet["games"][i] for i in packet["recent"][side]]
    if any(game["league"] != packet["target"]["league"] for game in games):
        raise ValueError("模型输入含非目标联赛比赛")
    samples = defaultdict(list)
    web_counts = defaultdict(int)
    apif_counts = defaultdict(int)
    fractions = defaultdict(list)

    def add(key, value, web=False, apif=False):
        if value is not None:
            samples[key].append(value)
            web_counts[key] += bool(web)
            apif_counts[key] += bool(apif)

    for game in games:
        idx = 0 if game["home"] == team else 1
        for position, direction in ((idx, "for"), (1 - idx, "against")):
            stats = game["statistics"][SIDES[position]]
            for period, score in (("goals", game["goals"]), ("half_goals", game["half"])):
                if score is not None:
                    observed_online = game.get("url") or game.get(
                        "half_from_web" if period == "half_goals" else "score_from_web"
                    )
                    add(f"{direction}.{period}", score[position], observed_online)
            for rate, numerator, denominator in RATE_COMPONENTS:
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
                        measurement.get("url") and measurement.get("source_method") != "apif_api",
                        measurement.get("source_method") == "apif_api",
                    )
    if games and games[0]["score_status"] != "ambiguous_kickoff":
        interval = instant(packet["target"]["kickoff_utc"]) - instant(games[0]["kickoff_utc"])
        add(
            "kickoff_interval_days",
            interval.total_seconds() / 86400,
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
    for key, count in apif_counts.items():
        if count:
            output[key]["apif_n"] = count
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
