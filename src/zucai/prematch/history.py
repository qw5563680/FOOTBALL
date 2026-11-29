"""As-of match history, regular-time technical observations and injury receipts."""

from collections import defaultdict
from datetime import timedelta

from sqlalchemy import inspect, select

from zucai.features.injuries import InjuryFeatures
from zucai.models import Match, MatchHalfStat, MatchInjury, MatchStat, Result, Team
from zucai.prematch.schema import (
    CONTEXT,
    METRICS,
    SIDES,
    cell,
    fixture,
    league_scope,
    numeric,
    physical,
    senior_club,
    slots,
    stamp,
)
from zucai.sources.apif_stats import instant


class History:
    def __init__(self, session):
        self.session = session
        self.tables = set(inspect(session.get_bind()).get_table_names())
        teams = session.execute(select(Team.id, Team.name, Team.aliases)).all()
        names = {row.id: row.name for row in teams}
        self.aliases = {
            row.name: sorted(
                {alias for alias in row.aliases or [] if ":" not in alias and senior_club(alias)}
            )
            for row in teams
            if senior_club(row.name)
        }
        self.league_teams = defaultdict(set)
        self.matches = {}
        self.groups = defaultdict(list)
        self.by_team = defaultdict(list)
        self.by_pair = defaultdict(list)
        self.results = {}
        self._injuries = None
        self.stats_cache = {}
        self.has_injuries = (
            "match_injuries" in self.tables
            and session.scalar(select(MatchInjury.id).limit(1)) is not None
        )
        for row in session.execute(select(Match.__table__)).mappings():
            m = dict(row, home=names[row["home_team_id"]], away=names[row["away_team_id"]])
            m["kickoff_utc"] = stamp(m["kickoff_utc"])
            self.matches[m["match_id"]] = m
            self.groups[physical(m)].append(m)
            self.league_teams[m["league"]].update(m[side] for side in SIDES)
        for row in session.execute(select(Result.__table__)).mappings():
            m = self.matches[row["match_id"]]
            if (
                m["status"] != "finished"
                or league_scope(m["league"]) is None
                or not all(senior_club(m[side]) for side in SIDES)
            ):
                continue
            if row["available_source"] not in ("captured", "published") or not row["available_utc"]:
                continue
            observed = instant(row["available_utc"])
            if instant(m["kickoff_utc"]) >= observed:
                continue
            self.results[m["match_id"]] = dict(row, available_utc=stamp(observed))
        for identity, group in self.groups.items():
            if any(m["match_id"] in self.results for m in group):
                self.by_pair[identity[:3]].append(identity)
                for team in (identity[1], identity[2]):
                    self.by_team[identity[0], team].append(identity)
        for rows in self.by_team.values():
            rows.sort(key=lambda v: v[3], reverse=True)

    def source_names(self, league, teams=None):
        teams = self.league_teams[league] if teams is None else teams
        return {name: self.aliases.get(name, ()) for name in sorted(teams)}

    def kickoff_conflict(self, identity, cutoff):
        return any(
            other != identity
            and abs(instant(other[3]) - instant(identity[3])) <= timedelta(hours=3)
            and any(
                (res := self.results.get(m["match_id"])) and instant(res["available_utc"]) <= cutoff
                for m in self.groups[other]
            )
            for other in self.by_pair[identity[:3]]
        )

    def recent(self, team, cutoff, *, league):
        games = []
        for identity in self.by_team[league, team]:
            if instant(identity[3]) >= cutoff:
                continue
            group = self.groups[identity]
            known = [
                (m, self.results[m["match_id"]])
                for m in group
                if m["match_id"] in self.results
                and instant(self.results[m["match_id"]]["available_utc"]) <= cutoff
            ]
            if not known:
                continue
            if self.kickoff_conflict(identity, cutoff) and any(
                physical(g)[:3] == identity[:3]
                and abs(instant(g["kickoff_utc"]) - instant(identity[3])) <= timedelta(hours=3)
                for g in games
            ):
                continue
            scores = {(r["home_goals"], r["away_goals"]) for _, r in known}
            match, result = min(
                known, key=lambda item: (item[1]["available_utc"], item[0]["match_id"])
            )
            halves = {
                (r["ht_home_goals"], r["ht_away_goals"])
                for _, r in known
                if r["ht_home_goals"] is not None and r["ht_away_goals"] is not None
            }
            half_evidence = None
            if len(halves) == 1:
                half_match, half_result = min(
                    (
                        (m, r)
                        for m, r in known
                        if r["ht_home_goals"] is not None and r["ht_away_goals"] is not None
                    ),
                    key=lambda item: (item[1]["available_utc"], item[0]["match_id"]),
                )
                half_evidence = dict(
                    score_source=half_match["result_provider"] or half_match["source"],
                    score_captured_utc=half_result["available_utc"],
                    score_clock_basis=half_result["available_source"],
                )
            games.append(
                dict(
                    **fixture(match),
                    goals=list(next(iter(scores))) if len(scores) == 1 else None,
                    half=list(next(iter(halves))) if len(halves) == 1 else None,
                    score_source=match["result_provider"] or match["source"],
                    score_captured_utc=result["available_utc"],
                    score_clock_basis=result["available_source"],
                    venue=None,
                    score_status="known" if len(scores) == 1 else "conflict",
                    half_conflict=len(halves) > 1,
                    half_archive_evidence=half_evidence,
                )
            )
            if self.kickoff_conflict(identity, cutoff):
                games[-1].update(goals=None, half=None, score_status="ambiguous_kickoff")
            if len(games) == 10:
                break
        return games

    def prefetch(self, games):
        ids = {item["match_id"] for game in games for item in self.groups.get(physical(game), ())}
        missing = sorted(ids - self.stats_cache.keys())
        for key in missing:
            self.stats_cache[key] = []
        for offset in range(0, len(missing), 500):
            subset = missing[offset : offset + 500]
            for table in (MatchStat, MatchHalfStat):
                if table.__tablename__ not in self.tables:
                    continue
                query = select(table.__table__).where(table.match_id.in_(subset))
                if table is MatchHalfStat:
                    query = query.where(table.period_basis == "1h", table.stat_key == "corners")
                else:
                    query = query.where(
                        table.eligible_90.is_(True),
                        table.extra_time_included.is_(False),
                        table.period_basis == "90",
                        table.stat_key.in_(METRICS),
                    )
                for row in self.session.execute(query).mappings():
                    key = "first_half_corners" if table is MatchHalfStat else row["stat_key"]
                    self.stats_cache[row["match_id"]].append((key, row))

    def stats(self, game, cutoff):
        cells = {side: slots(METRICS) for side in SIDES}
        if game["score_status"] == "ambiguous_kickoff":
            return cells
        self.prefetch([game])
        versions = {}
        items = (
            r for m in self.groups.get(physical(game), ()) for r in self.stats_cache[m["match_id"]]
        )
        for key, row in items:
            side = row["side"]
            available = instant(row["available_utc"] or row["captured_utc"])
            if (
                side not in SIDES
                or row["team_id"] != self.matches[row["match_id"]][side + "_team_id"]
                or row["availability_basis"] not in {"captured", "backfilled"}
                or (row["availability_basis"] == "captured" and not row["available_utc"])
                or not instant(row["captured_utc"]) <= available <= cutoff
            ):
                continue
            entry = (key, row["provider"], row["provider_fixture_id"], side)
            rank = (row["version"], row["captured_utc"])
            if entry not in versions or rank > versions[entry][0]:
                versions[entry] = rank, row
        pairs = defaultdict(dict)
        for (key, provider, fid, side), (_, row) in versions.items():
            if row["missing_reason"] or not numeric(key, row["value"]):
                continue
            pairs[key, provider, fid][side] = cell(
                row["value"],
                provider,
                source=row["raw_location"],
                sha256=row["raw_sha256"],
                captured_utc=stamp(row["captured_utc"]),
                stat_id=row["id"],
                period="first_half" if key == "first_half_corners" else "90",
            )
        # Select both sides from a single provider/fixture; a supplied zero stays zero.
        for (key, _, _), pair in sorted(
            pairs.items(), key=lambda p: (-len(p[1]), p[0][1] != "apif", p[0])
        ):
            if all(cells[side][key] is None for side in SIDES):
                for side, value in pair.items():
                    cells[side][key] = value
        return cells

    def context(self, match, cutoff):
        values = {s: slots(CONTEXT) for s in SIDES}
        if self.has_injuries:
            if self._injuries is None:
                self._injuries = InjuryFeatures(self.session)
            injuries = self._injuries.build(match, as_of=cutoff)
            for side in SIDES:
                for key, info in injuries[side].items():
                    if info["value"] is not None:
                        values[side][key] = cell(
                            info["value"],
                            "apif",
                            evidence=info["evidence"],
                            provenance=info["provenance"],
                        )
        return values
