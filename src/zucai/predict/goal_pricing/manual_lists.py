"""Hand-written name lists and standings halts that the full model reads without complaint."""

from collections import Counter, defaultdict

from zucai.predict.base import utc
from zucai.predict.goal_pricing.league_standings import (
    LeagueTables,
    _adjust,
    _fixture_key,
    _Game,
    _owners,
    _Table,
    _unique,
)
from zucai.predict.seasons import season_bounds, season_for
from zucai.sources.apif_stats import instant
from zucai.sources.sporttery import BEIJING

OK, LISTED, PROBLEM = "ok", "listed", "problem"
# Archived forecasts validate these names and classes. Only append, never remove or reclassify.
OUTCOMES = {
    "playoff_by_id": (OK, "按编号找到，不进表"),
    "playoff_by_names": (OK, "按主客队名和开球时刻找到，不进表"),
    "playoff_pending": (LISTED, "还没过赛季边界，要挡的这一场还没出现"),
    "playoff_missing": (PROBLEM, "已过赛季边界，要挡的这一场在本季比赛里没找到"),
    "playoff_short": (PROBLEM, "挡掉以后表里的队场数不够"),
    "ruling_by_id": (OK, "按编号找到改判"),
    "ruling_by_names": (OK, "按主客队名和开球时刻找到改判"),
    "added": (OK, "补进表"),
    "added_turned": (PROBLEM, "补进表了，可这两队同样的主客比反过来多两场，主客可能写反"),
    "points_applied": (OK, "加扣分用上了"),
    "not_effective": (LISTED, "未生效（生效时刻在截点以后）"),
    "season_empty": (PROBLEM, "本季截点前一场比赛也没有"),
    "name_not_unique": (PROBLEM, "队名在本季没有唯一对上"),
    "names_differ": (PROBLEM, "按编号找到了，但写的主客队名和库里那场不一样"),
    "team_not_in_table": (PROBLEM, "加扣分的队不在表里"),
    "off_list": (PROBLEM, "本季比赛里出现、名单上没有"),
    "never_played": (PROBLEM, "已过赛季边界，名单上有却一场也没出现"),
    "not_yet_played": (LISTED, "还没过赛季边界，名单上有还没出现"),
    "league_absent": (PROBLEM, "起止日已开始，这项赛事在模型输入里一场也没有"),
    "host_absent": (PROBLEM, "届次已结束，东道主在这届这项赛事的比赛里一次也没出现"),
    "host_seen": (OK, "东道主在这届比赛里出现过"),
    "host_pending": (LISTED, "届次还没结束，东道主还没出现"),
    "not_started": (LISTED, "届次还没开始"),
    "fixture_matched": (OK, "单场规则对上了"),
    "fixture_absent": (PROBLEM, "日期在截点以前，没有一场对得上"),
    "fixture_pending": (LISTED, "日期在截点以后，目标里还没有"),
    "playoff_by_round": (OK, "这一场自己带着轮次，本来就不进表"),
}
_ACTIONS = {
    "ruling_by_id": "改判",
    "ruling_by_names": "改判",
    "names_differ": "改判",
    "added": "加进表",
    "added_turned": "加进表",
    "name_not_unique": "队名未唯一对上",
    "season_empty": "队名未唯一对上",
}


def _sides(game):
    return dict(
        home=game.home_name, away=game.away_name, home_id=int(game.home), away_id=int(game.away)
    )


def _failed(results, error):
    if not error:
        return None
    game = next((g for g in results.values() if g.match_id == error[0]), None)
    return _sides(game) if game else None


def _playoff_outcome(zone, game, by_id, by_round, written, clubs, ended):
    if game is None and by_round:
        return "playoff_by_round"
    if game is None:
        return "playoff_missing" if ended else "playoff_pending"
    if by_id and written != (game.home_name, game.away_name):
        return "names_differ"
    if ended and any(
        team in clubs and clubs[team].played < zone.games(clubs[team])
        for team in (game.home, game.away)
    ):
        return "playoff_short"
    return "playoff_by_id" if by_id else "playoff_by_names"


def _rulings(zone, active, audit, games, aliases, clubs, *, ended, results, outside=()):
    """Classify every list entry from the same lookups that the table builder makes."""
    owners = _owners(games)
    unique = _unique(owners)
    rows = []
    for change, item in zip(active, audit, strict=True):
        row = dict(kind=change.kind)
        if change.effective_utc is not None:
            row["effective_utc"] = change.effective_utc.isoformat()
        if change.kind == "points":
            written = (change.team,)
            row.update(team=change.team, change=change.points)
            team = unique.get(change.team)
            if not games:
                outcome = "season_empty"
            elif team is None:
                outcome = "name_not_unique"
            elif team not in clubs:
                outcome = "team_not_in_table"
                row["team_id"] = team
            else:
                outcome = "points_applied"
                row["team_id"] = team
            if item.get("team_id") != team:
                raise ValueError(f"{change.team} 加扣分的自查与建表不一致")
        else:
            written = (change.home, change.away)
            row.update(
                match=change.match_id,
                home=change.home,
                away=change.away,
                kickoff_utc=change.kickoff_utc.isoformat(),
            )
            identity = _fixture_key(change, aliases, unique)
            home, away, _ = identity
            by_id = change.match_id in aliases
            original = games.get(identity)
            if original is not None:
                row["found"] = dict(match=original.match_id, **_sides(original))
            if change.kind == "playoff":
                by_round = change.match_id in outside or (*written, change.kickoff_utc) in outside
                outcome = (
                    _playoff_outcome(zone, original, by_id, by_round, written, clubs, ended)
                    if games
                    else "season_empty"
                )
                if (
                    (original is not None and identity in results)
                    or item["action"] != ("不进表" if original else "没找到")
                    or item["match_id"] != change.match_id
                    or item["source"] != (original.match_id if original else None)
                    or item["teams"] != [home, away]
                    or item["kickoff"] != identity[2].isoformat()
                    or item["score"] != ([original.scored, original.conceded] if original else None)
                ):
                    raise ValueError(f"{change.match_id} 附加赛的自查与建表不一致")
            elif not games:
                outcome = "season_empty"
            elif original is not None:
                named = (original.home_name, original.away_name)
                differs = by_id and written != named
                outcome = "names_differ" if differs else f"ruling_by_{'id' if by_id else 'names'}"
            elif home is not None and away is not None and home != away:
                played = Counter((g.home, g.away) for g in results.values())
                # Every format gives both clubs about as many home games against each other.
                turned = played[home, away] - played[away, home] >= 2
                outcome = "added_turned" if turned else "added"
                row.update(home_id=home, away_id=away)
            else:
                outcome = "name_not_unique"
            if change.kind == "result" and item["action"] != _ACTIONS[outcome]:
                raise ValueError(f"{change.match_id} 改判的自查与建表不一致")
        if outcome in ("name_not_unique", "season_empty"):
            row["candidates"] = {name: sorted(owners.get(name, ())) for name in written}
        rows.append(dict(row, outcome=outcome, status=OUTCOMES[outcome][0]))
    for change in zone.adjustments:
        if change in active:
            continue
        row = dict(kind=change.kind, effective_utc=change.effective_utc.isoformat())
        if change.kind == "points":
            row.update(team=change.team, change=change.points)
        else:
            row.update(
                match=change.match_id,
                home=change.home,
                away=change.away,
                kickoff_utc=change.kickoff_utc.isoformat(),
            )
        rows.append(dict(row, outcome="not_effective", status=LISTED))
    return rows


class TableCensus(LeagueTables):
    """Compare every incremental snapshot to a full kickoff-ordered rebuild."""

    def __init__(self, rows, zones, rounds=None, *, cutoff=None):
        self.played = {}
        self.details = {}
        self.notes = {}
        self.cutoff = cutoff
        rows = list(rows)
        self.outside = self._outside(rows, zones, rounds or {})
        super().__init__(rows, zones, rounds)
        for key, zone in zones.items():
            if key not in self.details and zone.adjustments:
                self._inspect(key, zone, [], [], [])

    def _outside(self, rows, zones, rounds):
        """Known fixtures that their own round keeps out of a table with listed play-offs."""
        listed = {
            k for k, zone in zones.items() if any(a.kind == "playoff" for a in zone.adjustments)
        }
        leagues = {league for league, _ in listed}
        found = defaultdict(set)
        for row in rows:
            if row["league"] not in leagues or row.get("available_utc") is None:
                continue
            kickoff = utc(row["kickoff_utc"])
            key = row["league"], season_for(kickoff, row["league"])
            label = row.get("round_name") or rounds.get(row["match_id"])
            known = self.cutoff is None or utc(row["available_utc"]) < self.cutoff
            if key in listed and known and not zones[key].accepts(label):
                found[key] |= {row["match_id"], (row.get("home"), row.get("away"), kickoff)}
        return found

    def _build_checkpoints(self, rows, zone):
        stamps, states = super()._build_checkpoints(rows, zone)
        first = rows[0][2]
        league = first["league"]
        key = league, season_for(first["kickoff_utc"], league)
        self._inspect(key, zone, rows, stamps, states)
        return stamps, states

    def _inspect(self, key, zone, rows, stamps, states):
        games, aliases = {}, {}
        events = defaultdict(list)
        for stamp, _, row in sorted(rows, key=lambda x: x[:2]):
            events[stamp].append(_Game.from_row(row))
        if set(events) != {t for t, kind in stamps if kind}:
            raise ValueError(f"{key} 自查比分时间点与建表不一致")
        previous = False
        stops = []
        halted = []
        formed = False
        split = {}
        points_seen = valid = 0
        announcements = []
        table = _Table(zone)
        results = games
        for (at, kind), state in zip(stamps, states, strict=True):
            if self.cutoff is not None and (at > self.cutoff or (kind and at == self.cutoff)):
                break
            if kind:
                for game in events[at]:
                    games.setdefault(game.identity, game)
                    aliases[game.match_id] = game.identity
                points_seen += 1
                valid += int(state is not None)
            else:
                announcements.append(dict(at=at.isoformat(), valid=state is not None))
            active = [a for a in zone.adjustments if a.active_at(at)]
            results, points = _adjust(games, active, aliases) if active else (games, {})
            table = _Table(zone, points)
            if table.extend(results.values()) != state:
                raise ValueError(f"{key} {at} 与从头重算不一致")
            if state and table.split and not split:
                split = {c.team: c.group for c in state}
            if previous and not state:
                stops.append(dict(at=at.isoformat(), failure=table.error))
                halted.append(_failed(results, table.error))
            if not previous and state and stops:
                stops[-1]["restored"] = at.isoformat()
            previous = bool(state)
            formed = formed or previous
        # The final table of the loop is what a prediction at the cutoff reads.
        last = dict(error=table.error, game=_failed(results, table.error), clubs=len(table.clubs))

        audit = []
        active = [a for a in zone.adjustments if a.active_at(self.cutoff)]
        results, _ = _adjust(games, active, aliases, audit)
        for item, change in zip(audit, active, strict=True):
            if change.effective_utc is not None:
                item["effective_utc"] = change.effective_utc.isoformat()
            if "team_id" in item:
                item["in_table"] = item["team_id"] in table.clubs
        ended = self.cutoff is None or season_bounds(key[1], key[0])[1] <= self.cutoff
        rulings = _rulings(
            zone,
            active,
            audit,
            games,
            aliases,
            table.clubs,
            ended=ended,
            results=results,
            outside=self.outside[key],
        )
        for a in zone.adjustments:
            if a in active:
                continue
            audit.append(
                dict(action="未生效", effective_utc=a.effective_utc.isoformat(), note=a.note)
            )
        skipped = set(table.skipped)
        self.played[key] = Counter(
            team
            for game in results.values()
            if game.match_id not in skipped
            for team in (game.home, game.away)
        )
        self.details[key] = dict(
            timestamps=points_seen,
            valid=valid,
            stops=stops,
            skipped=sorted(skipped),
            split=split,
            announcements=announcements,
            adjustments=audit,
            off_list=[
                (g.match_id, name)
                for g in games.values()
                for name in (g.home_name, g.away_name)
                if zone.members and name not in table.conferences
            ],
        )
        self.notes[key] = dict(
            rulings=rulings,
            names={name for g in games.values() for name in (g.home_name, g.away_name)},
            off_list=[
                dict(match=g.match_id, name=name, **_sides(g))
                for g in sorted(games.values(), key=lambda g: g.order)
                for name in (g.home_name, g.away_name)
                if zone.members and name not in table.conferences
            ],
            halted=halted,
            formed=formed,
            last=last,
        )


def _item(outcome, **fields):
    return dict(fields, outcome=outcome, status=OUTCOMES[outcome][0])


def _adjustments(census, zones):
    rows = []
    for key, zone in sorted(zones.items()):
        if zone.adjustments:
            rows.extend(
                dict(league=key[0], season=key[1], **row) for row in census.notes[key]["rulings"]
            )
    return rows


def _conferences(census, zones, cutoff):
    seasons, rows = 0, []
    for key, zone in sorted(zones.items()):
        start, end = season_bounds(key[1], key[0])
        if not zone.members or start >= cutoff:
            continue
        seasons += 1
        note = census.notes.get(key, {})
        place = dict(league=key[0], season=key[1])
        rows.extend(_item("off_list", **place, **row) for row in note.get("off_list", ()))
        outcome = "never_played" if end <= cutoff else "not_yet_played"
        seen = note.get("names", ())
        rows.extend(
            _item(outcome, **place, name=name)
            for group in zone.members
            for name in group
            if name not in seen
        )
    return dict(seasons=seasons, items=rows)


def _venues(rows, targets, venues, cutoff):
    items = []
    editions = sum(map(len, venues.editions.values()))
    if editions or venues.fixtures:
        today = instant(cutoff).astimezone(BEIJING).date()
        leagues, seen, matched = set(), defaultdict(set), set()
        for row in (*rows, *targets):
            league = row.get("league")
            leagues.add(league)
            if not row.get("home") or not row.get("away"):
                continue
            sides = frozenset((row["home"], row["away"]))
            day = instant(row["kickoff_utc"]).astimezone(BEIJING).date()
            matched.update(
                rule
                for rule in ((league, day, sides), (None, day, sides))
                if rule in venues.fixtures
            )
            for edition in venues.editions.get(league, ()):
                if edition.starts <= day <= edition.ends:
                    seen[league, edition.edition].update(sides)
        for league, entries in sorted(venues.editions.items()):
            for entry in entries:
                place = dict(
                    rule="edition",
                    league=league,
                    edition=entry.edition,
                    start_beijing=entry.starts.isoformat(),
                    end_beijing=entry.ends.isoformat(),
                )
                if entry.starts > today:
                    items.append(_item("not_started", **place))
                elif league not in leagues:
                    items.append(_item("league_absent", **place))
                else:
                    for host in sorted(entry.hosts):
                        outcome = (
                            "host_seen"
                            if host in seen[league, entry.edition]
                            else "host_absent"
                            if entry.ends < today
                            else "host_pending"
                        )
                        items.append(_item(outcome, **place, name=host))
        for league, day, sides in sorted(
            venues.fixtures, key=lambda rule: (rule[1], rule[0] or "", sorted(rule[2]))
        ):
            outcome = (
                "fixture_matched"
                if (league, day, sides) in matched
                else "fixture_absent"
                if day < today
                else "fixture_pending"
            )
            place = dict(
                rule="fixture", league=league, date_beijing=day.isoformat(), teams=sorted(sides)
            )
            if (league, day, sides) in venues.hosts:
                place["name"] = venues.hosts[league, day, sides]
            items.append(_item(outcome, **place))
    return dict(editions=editions, fixtures=len(venues.fixtures), items=items)


def _tables(census, zones, cutoff):
    seasons, stops, never = 0, [], []
    for key, zone in sorted(zones.items()):
        detail = census.details.get(key)
        if detail is None or not detail["timestamps"] or season_bounds(key[1], key[0])[0] >= cutoff:
            continue
        seasons += 1
        note = census.notes[key]
        place = dict(league=key[0], season=key[1])
        for stop, game in zip(detail["stops"], note["halted"], strict=True):
            match, reason = stop["failure"] or (None, "球队数与配置不符")
            stops.append(
                dict(
                    place,
                    at=stop["at"],
                    match=match,
                    reason=reason,
                    restored=stop.get("restored"),
                    **(game or {}),
                )
            )
        played = census.played.get(key, {})
        most = max(played.values(), default=0)
        if not note["formed"] and most >= 3:
            last = note["last"]
            match, reason = last["error"] or (None, "出现的球队数与配置不符")
            never.append(
                dict(
                    place,
                    actual_teams=len(played),
                    expected_teams=zone.teams,
                    most_played=most,
                    match=match,
                    reason=reason,
                    **(last["game"] or {}),
                )
            )
    return dict(seasons=seasons, stops=stops, never_formed=never)


def inspect_hand_lists(rows, targets, zones, rounds, venues, cutoff, *, census=None):
    """Read-only section for the health check. Reuses the given census of the same rows."""
    cutoff = utc(cutoff)
    if census is None:
        census = TableCensus(rows, zones, rounds, cutoff=cutoff)
    adjustments = _adjustments(census, zones)
    conferences = _conferences(census, zones, cutoff)
    neutral = _venues(rows, targets, venues, cutoff)
    tables = _tables(census, zones, cutoff)
    counts = dict(
        adjustments=sum(row["status"] == PROBLEM for row in adjustments),
        conferences=sum(row["status"] == PROBLEM for row in conferences["items"]),
        venues=sum(row["status"] == PROBLEM for row in neutral["items"]),
        league_tables=len(tables["stops"]) + len(tables["never_formed"]),
    )
    return dict(
        problems=sum(counts.values()),
        problem_counts=counts,
        adjustments=adjustments,
        conferences=conferences,
        venues=neutral,
        league_tables=tables,
    )
