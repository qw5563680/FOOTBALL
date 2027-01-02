"""Count model-visible rows and feature values at a single full-profile cutoff."""

from collections import Counter, defaultdict
from math import isfinite
from statistics import fmean

from zucai.predict.base import utc
from zucai.predict.goal_pricing import history, model
from zucai.predict.goal_pricing.absence_history import SIDES
from zucai.predict.goal_pricing.same_level_form import WINDOWS, FormHistory
from zucai.predict.goal_pricing.t164_expected_lineup import ExpectedLineups
from zucai.predict.goal_pricing.t164_model import _full_absence_counts
from zucai.predict.goal_pricing.t164_players import FULL_PLAYER_FEATURES
from zucai.predict.goal_pricing.t263_on_pitch import minutes_evidence
from zucai.predict.goal_pricing.t263_referees import Referees
from zucai.predict.goal_pricing.t263_transfers import TransfersMissing

TEAM = model.earned_feature_names(extended=True, metric_profile=model.FULL_METRIC_PROFILE)
STANDINGS = (
    "played",
    "remaining",
    "points",
    "rank",
    "gap_leader",
    "gap_europe",
    "gap_relegation",
    "mathematically_no_stakes",
    "no_stakes",
    "season_progress",
    "leader_pressure",
    "europe_pressure",
    "relegation_pressure",
)
CONTEXT = ("rest_days", "recent14", "season_games", "new_coach_first_five", "coach_state")
RECONCILE = ("unblocked_shots", "shots_on_target", "passes", "yellow_cards", "red_cards")


class Values:
    """Streaming census. Missing and constant are different states."""

    def __init__(self):
        self.count = 0
        self.present = 0
        self.first = None
        self.constant = True

    def add(self, value):
        self.count += 1
        if value is None or (isinstance(value, float) and not isfinite(value)):
            return
        if not self.present:
            self.first = value
        elif self.first != value:
            self.constant = False
        self.present += 1

    def summary(self):
        return dict(
            count=self.count,
            missing=self.count - self.present,
            missing_fraction=(self.count - self.present) / self.count if self.count else None,
            state="empty"
            if not self.present
            else "constant"
            if self.constant and self.count == self.present
            else "varying",
        )


class Audit:
    def __init__(self, cutoff):
        self.cutoff = cutoff
        self.latest = {}
        self.late = Counter()
        self.assumed = Counter()
        self.target_late = Counter()
        self.lineups = Counter()

    def observe(self, key, stamp, *, target=False, kickoff=None, assumed=False):
        if stamp is None:
            return
        stamp = utc(stamp)
        if target:
            if (
                stamp > self.cutoff
                or stamp >= kickoff
                or (key == "lineup" and stamp == self.cutoff)
            ):
                self.target_late[key] += 1
        else:
            if stamp >= self.cutoff:
                self.late[key] += 1
            if key not in self.latest or stamp > self.latest[key]:
                self.latest[key] = stamp
            if assumed:
                self.assumed[key] += 1

    def summary(self, market_fields):
        return dict(
            latest_utc={k: v.isoformat() for k, v in self.latest.items()},
            after_cutoff=self.late,
            target_after_cutoff=self.target_late,
            monday_backfills=self.assumed,
            official_lineups=self.lineups,
            market_fields=market_fields,
            violations=self.late.total() + self.target_late.total() + len(market_fields),
        )


def _selected_events(corpus, row, cutoff):
    events = history._select_provider(
        history._latest(corpus._events, row["member_ids"], cutoff, history.CONSERVATIVE)
    )
    if events:
        events, _ = history._whole_event_page(
            events, corpus._event_pages.get(events[0][0].fixture_id, ()), cutoff
        )
    return events


def _technical_audit(corpus, row, audit):
    members = row["member_ids"]
    audit.observe("results", row["available_utc"])
    audit.observe("technical", row["technical_available_utc"])
    audit.observe("team_blanks", row.get("team_blank_available_utc"))
    # Use the same whole-page and provider selection as the corpus, including revised records.
    if row["stat_tier"] != "none":
        numeric = history._latest(corpus._statistics, members, audit.cutoff, history.CONSERVATIVE)
        stats, _, _ = corpus._full_team_stats(members, audit.cutoff, history.CONSERVATIVE, numeric)
        for item, seen in history._select_provider(stats):
            audit.observe("stats", seen, assumed=item.three_hours != item.conservative)
    if row["home_events"] or row["away_events"]:
        events = _selected_events(corpus, row, audit.cutoff)
        goals = Counter()
        for item, seen in events:
            audit.observe("events", seen, assumed=item.three_hours != item.conservative)
            kind, detail = item.value[:2]
            if kind == "Goal" and detail.lower() not in {
                "missed penalty",
                "cancelled goal",
                "disallowed goal",
            }:
                goals[item.side] += 1
        return goals
    return None


def _team_total(stats, feature):
    """The provider leaves blocked shots out of its player totals, but not out of the team's."""
    if feature != "unblocked_shots":
        return stats.get(feature)
    shots, blocked = stats.get("shots"), stats.get("shots_blocked")
    return None if shots is None or blocked is None else shots - blocked


def _player_comparison(appearances, stats, comparisons):
    if len(appearances) < 11:
        return
    for feature in RECONCILE:
        total = _team_total(stats, feature)
        if total is None:
            continue
        i = FULL_PLAYER_FEATURES.index("shots" if feature == "unblocked_shots" else feature)
        values = [p.per90[i] * p.minutes / 90 for p in appearances]
        if all(map(isfinite, values)):
            comparisons[feature]["checked"] += 1
            if abs(sum(values) - total) > 1e-6:
                comparisons[feature]["different"] += 1


def _dates_and_features(players, row, side, appearances, audit, census):
    kickoff = row["kickoff_utc"]
    at = audit.cutoff
    members = players._members(row, at)
    latest = players._latest_players(members, side, kickoff, at)
    for player in appearances:
        record = latest[player.player]
        audit.observe("players", record.effective, assumed=record.effective != record.available)
        for key, value in zip(FULL_PLAYER_FEATURES, player.per90, strict=True):
            census["player." + key].add(value)
    lineup = players._lineup(players._members(row, kickoff), side, kickoff, pregame=True)
    if lineup:
        audit.lineups["training"] += 1
        audit.observe("lineup", lineup.evidence["captured_utc"])
    return bool(lineup)


def _absences(row, side, audit, *, target=False):
    cell = row.get(side + "_absence") or {}
    if cell.get("listed"):
        key = "absence"
        stamp = cell.get("available_utc")
        if target or cell.get("source") == "captured":
            clocks = [utc(t) for t in (stamp, cell.get("captured_utc")) if t is not None]
            stamp = max(clocks, default=None)
        audit.observe(
            key,
            stamp,
            assumed=cell.get("source") in {"backfilled", "daily_backfilled"},
            target=target,
            kickoff=row["kickoff_utc"],
        )
        count = _full_absence_counts(row, audit.cutoff, training=not target)[0][SIDES.index(side)]
        if not isfinite(count):
            return dict(cell, listed=False, missing_n=None, reason="no_usable_count")
    return cell


def _schedule(schedule, tables, row, side, clock, form):
    upcoming = schedule.next_match(row, side, clock, domestic_league=form["league"])
    standings = tables.context(row, side, clock)
    return upcoming, standings


class Census:
    def __init__(self, cutoff):
        self.audit = Audit(cutoff)
        self.years = defaultdict(Counter)
        self.values = defaultdict(lambda: defaultdict(Values))
        self.missing = defaultdict(Counter)
        self.reasons = defaultdict(Counter)
        self.comparisons = defaultdict(Counter)
        self.absence_reasons = defaultdict(Counter)
        self.consumed = defaultdict(set)

    def seen(self, row, key, present, reason):
        year = str(row["kickoff_utc"].year)
        if present:
            self.years[year][key] += 1
            if key in {"coach", "players", "events", "stats", "pregame"}:
                self.consumed[key].add(row["match_id"])
        else:
            self.reasons[year][key + "." + reason] += 1
            if int(year) >= self.audit.cutoff.year - 3:
                self.missing[key][row["league"]] += 1

    def training(self, corpus, rows, schedule, tables, trial):
        forms = FormHistory(rows)
        for row in rows:
            kickoff = row["kickoff_utc"]
            year = str(kickoff.year)
            counts = self.years[year]
            counts["matches"] += 1
            census = self.values[year]
            tier = row["stat_tier"]
            counts[tier] += 1
            if tier != "none":
                self.consumed[tier].add(row["match_id"])
            if kickoff.year >= self.audit.cutoff.year - 3:
                for name in model.STAT_TIERS:
                    if tier != name:
                        self.missing[name][row["league"]] += 1
            self.seen(row, "stats", row["stat_tier"] != "none", "no_visible_90_minute_stats")
            goals = _technical_audit(corpus, row, self.audit)
            self.seen(row, "events", goals is not None, "no_usable_page")
            if goals is not None:
                self.comparisons["goals"]["checked"] += 1
                if any(goals[s] != row[s + "_goals"] for s in SIDES):
                    self.comparisons["goals"]["different"] += 1
            self.seen(row, "neutral", row.get("neutral_venue"), "not_marked_neutral")
            census["neutral_venue"].add(row.get("neutral_venue", False))
            for key in ("away_ground", "promotion_playoff"):
                counts[key] += bool(row.get(key))
            form = forms.features(
                row,
                kickoff,
                shrink=trial.shrinkage,
                opponent_adjusted=trial.opponent_adjusted,
                include_match_ids=False,
            )
            has_coach = False
            for side in SIDES:
                counts["sides"] += 1
                has_coach |= row.get(side + "_coach_id") is not None
                self.audit.observe("coach", row.get(side + "_coach_available_utc"))
                features = model._side_features(
                    row, side, extended=True, metric_profile=model.FULL_METRIC_PROFILE
                )
                for key, value in zip(
                    TEAM, features[1] if features else [None] * len(TEAM), strict=True
                ):
                    census["team." + key].add(value)
                events = row[side + "_events"]
                for name in ("own_goals", "red_fraction", "penalties"):
                    census["events." + name].add(events.get(name))
                context = row[side + "_context"]
                for key in CONTEXT:
                    census["context." + key].add(context[key])
                counts["coach_" + context["coach_state"]] += 1
                cell = _absences(row, side, self.audit)
                reason = cell.get("reason") or "unknown"
                if cell.get("listed"):
                    self.consumed["absence"].add(row["match_id"])
                self.seen(row, "absence_" + side, cell.get("listed"), reason)
                self.absence_reasons[side]["listed" if cell.get("listed") else reason] += 1
                census["absence.missing_n"].add(cell.get("missing_n"))
                window = form[side]
                self.seen(row, "form", not window["reference_only"], "reference_only")
                counts["reference_only"] += int(window["reference_only"])
                for size, values in window["windows"].items():
                    for name, value in values.items():
                        census[f"form.{size}.{name}"].add(value)
                upcoming, standing = _schedule(schedule, tables, row, side, kickoff, window)
                self.seen(row, "next_match", upcoming, "no_unique_proven_schedule")
                self.seen(row, "standings", standing, "no_table_at_cutoff")
                for key in STANDINGS:
                    census["standings." + key].add((standing or {}).get(key))
                for key in ("days", "kind"):
                    census["next_match." + key].add((upcoming or {}).get(key))
            counts["absence"] += int(row["match_id"] in self.consumed["absence"])
            self.seen(row, "coach", has_coach, "no_coach_id")

    def player_inputs(self, players, rows, prepared, targets):
        at = self.audit.cutoff
        for row in rows:
            kickoff = row["kickoff_utc"]
            census = self.values[str(kickoff.year)]
            members = players._members(row, at)
            appearances = players._match_appearances(members, kickoff, at)
            has_lineup = False
            for side, squad in zip(SIDES, appearances, strict=True):
                if squad:
                    self.consumed["player_" + side].add(row["match_id"])
                official = _dates_and_features(players, row, side, squad, self.audit, census)
                has_lineup |= official
                _player_comparison(squad, row[side + "_stats"], self.comparisons)
                census["lineup.official"].add(official)
            self.seen(row, "players", any(appearances), "no_eligible_appearance")
            self.seen(row, "pregame", has_lineup, "no_verified_pregame_xi")
        for row, entry in zip((r for r in prepared for _ in SIDES), targets, strict=True):
            lineup = players._lineup(players._members(row, at), entry["side"], at, pregame=True)
            entry["players"] = bool(
                self.consumed["player_home"].intersection(entry.pop("_home_games"))
            )
            away_games = entry.pop("_away_games")
            entry["players"] |= bool(self.consumed["player_away"].intersection(away_games))
            if lineup:
                self.audit.lineups["targets"] += 1
                self.audit.observe(
                    "lineup",
                    lineup.evidence["captured_utc"],
                    target=True,
                    kickoff=row["kickoff_utc"],
                )
                entry["lineup"] = lineup.evidence

    def summary(self, rows, linked, raw):
        # A merged match can represent several linked source IDs. Account for each
        # once, without subtracting a batch of target teams from a year of matches.
        training = {member: r["match_id"] for r in rows for member in r["member_ids"]}
        drops = defaultdict(Counter)
        unlinked = defaultdict(Counter)
        for year, values in raw.items():
            for key, n in values.items():
                if key.endswith("_linked"):
                    field = key.removesuffix("_linked")
                    if n < values[field]:
                        unlinked[year][
                            field + ".no_match" if field == "absence" else field + ".team_mismatch"
                        ] += values[field] - n
        for (year, key), members in linked.items():
            selected = set()
            for member in members:
                match = training.get(member)
                if match is None:
                    reason = "outside_training"
                elif key in {"postgame", "lineup"}:
                    if key == "lineup" and match in self.consumed["pregame"]:
                        continue
                    reason = "not_pregame_xi"
                elif match not in self.consumed[key]:
                    reason = (
                        "different_tier_or_unavailable"
                        if key in model.STAT_TIERS
                        else "no_usable_input"
                    )
                elif match in selected:
                    reason = "same_match"
                else:
                    selected.add(match)
                    continue
                drops[year][key + "." + reason] += 1
        for census in self.values.values():
            for name in FULL_PLAYER_FEATURES:
                census.setdefault("player." + name, Values())
        return dict(
            years=self.years,
            reasons=self.reasons,
            absence_reasons=self.absence_reasons,
            unlinked=unlinked,
            linked_drops=drops,
            most_missing={
                k: dict(sorted(c.items(), key=lambda x: (-x[1], x[0]))[:20])
                for k, c in self.missing.items()
            },
        )

    def features(self):
        return {
            year: {key: item.summary() for key, item in counters.items()}
            for year, counters in self.values.items()
        }


def added_inputs(pitch, rows, cutoff):
    """What the inputs of T263 read by year, and the on-pitch scores of this month."""
    years = defaultdict(Counter)
    for row in rows:
        counts = years[str(row["kickoff_utc"].year)]
        members = pitch.players._members(row, cutoff)
        for side in SIDES:
            lineup = pitch.players._lineup(members, side, cutoff)
            counts["bench"] += bool(lineup and lineup.bench)
        page = pitch.page(members, cutoff)
        if page is not None:
            counts["event_pages"] += 1
            counts["video"] += page.video
            counts["sent_off"] += sum(map(len, page.sent_off))
            counts["stitched"] += pitch.game(row, members, page, cutoff) is not None
    month = cutoff.normalize().replace(day=1)
    known = (row for row in rows if row["available_utc"] < month)
    return dict(
        years=years,
        month_utc=month.isoformat(),
        on_pitch=pitch.scores(month, known).receipt,
        absent_minutes=_absent_minutes(pitch.players, rows, cutoff),
        transfers=_transfers(pitch.players, rows, cutoff),
        halves=_halves(pitch.players, rows, cutoff),
        referees=_referees(pitch, rows, cutoff),
    )


def _absent_minutes(players, rows, cutoff):
    """Sides with a usable roster, and how many men who play every minute they miss on average."""
    lineups, counts = ExpectedLineups(players, rows, cutoff, None, {}, {}), []
    for row in rows:
        missing, _ = players._absences.training_players(row, cutoff)
        for side, absent in zip(SIDES, missing, strict=True):
            if absent is not None:
                recent = lineups.recent(row[f"{side}_id"], row["kickoff_utc"])
                counts.append(minutes_evidence(absent, recent)["absent_minutes"])
    counts = [count for count in counts if count is not None]
    return dict(sides=len(counts), average=fmean(counts) if counts else None)


def _transfers(players, rows, cutoff):
    """By year, the sides this input knows and the full matches they lost and gained on average."""
    try:
        moves = players.transfers
    except TransfersMissing as exc:
        return dict(reason=str(exc))
    lineups, memo = ExpectedLineups(players, rows, cutoff, None, {}, {}), {}
    years = defaultdict(list)
    for row in rows:
        at = row["kickoff_utc"]
        for side in SIDES:
            team = row[f"{side}_id"]
            games = lineups.recent(team, at)
            gone = moves.gone(team, at, games)
            values, _ = moves.evidence(team, at, games, gone, None, lineups.recent, memo)
            if values["left_minutes"] is not None:
                years[str(at.year)].append((values["left_minutes"], values["joined_minutes"]))
    return dict(
        rows=moves.receipt["rows"],
        years={
            year: dict(sides=len(sides), left=fmean(left), joined=fmean(joined))
            for year, sides in years.items()
            for left, joined in [zip(*sides, strict=True)]
        },
    )


def _halves(players, rows, cutoff):
    """By year, the matches measured half by half by this cutoff."""
    history = players.halves
    if not history.receipt["files"]:
        return dict(reason="库旁边没有上下半场的文件")
    years = defaultdict(lambda: Counter(matches=0, with_halves=0))
    for row in rows:
        counts = years[str(row["kickoff_utc"].year)]
        counts["matches"] += 1
        page = history.page(players._members(row, cutoff), cutoff.value)
        counts["with_halves"] += page is not None
    return dict(years={year: dict(counts) for year, counts in years.items()})


def _referees(pitch, rows, cutoff):
    """By year, the matches with a name, with one before the kickoff, and with a number."""
    history = pitch.players.referees
    if not history.receipt["files"]:
        return dict(reason="库旁边没有裁判名字的文件")
    referees = Referees(history, rows, cutoff, pitch)
    years = defaultdict(lambda: (Counter(matches=0, named=0, early=0), []))
    for index, row in enumerate(rows):
        counts, numbers = years[str(row["kickoff_utc"].year)]
        counts["matches"] += 1
        if referees.named[index]:
            counts["named"] += 1
            counts["early"] += referees.evidence(row)["name"] is not None
        if referees.measured[index]:
            numbers.append(float(referees.training[index]))
    return dict(
        men=len(set(referees.men.values())),
        years={
            year: dict(
                counts,
                measured=len(numbers),
                lowest=min(numbers, default=None),
                mean=fmean(numbers) if numbers else None,
                highest=max(numbers, default=None),
            )
            for year, (counts, numbers) in years.items()
        },
    )


def target_rows(rows, form_history, schedule, tables, trial, audit):
    result = []
    for row in rows:
        at = audit.cutoff
        form = form_history.features(
            row, at, shrink=trial.shrinkage, opponent_adjusted=trial.opponent_adjusted
        )
        for side in SIDES:
            entry = form[side]
            upcoming, standing = _schedule(schedule, tables, row, side, at, entry)
            roster = _absences(row, side, audit, target=True)
            longest = entry["windows"][max(WINDOWS)]
            recent = [form_history._rows[match] for match in longest["match_ids"]]
            by_side = {
                s: [r["match_id"] for r in recent if r[s + "_id"] == row[side + "_id"]]
                for s in SIDES
            }
            tiers = Counter(
                r["stat_tier"] for r in recent if r["match_id"] in longest["technical_match_ids"]
            )
            event_pages = sum(bool(r["home_events"] or r["away_events"]) for r in recent)
            result.append(
                dict(
                    match_id=row["match_id"],
                    league=row["league"],
                    year=row["kickoff_utc"].year,
                    kickoff_utc=row["kickoff_utc"].isoformat(),
                    side=side,
                    team=row.get(side),
                    team_id=row[side + "_id"],
                    technical_tiers=tiers,
                    event_pages=event_pages,
                    _home_games=by_side["home"],
                    _away_games=by_side["away"],
                    coach=row[side + "_context"]["coach_state"],
                    standings=standing,
                    next_match=upcoming,
                    lineup=None,
                    neutral=bool(row.get("neutral_venue")),
                    away_ground=bool(row.get("away_ground")),
                    reference_only=entry["reference_only"],
                    windows={
                        str(n): dict(
                            count=w["count"],
                            technical=w["technical_count"],
                            earned=w["earned_count"],
                        )
                        for n, w in entry["windows"].items()
                    },
                    absence=dict(
                        listed=roster.get("listed", False),
                        count=roster.get("missing_n"),
                        reason=roster.get("reason"),
                        source=roster.get("source"),
                        sha256=roster.get("raw_sha256"),
                        captured=str(roster["captured_utc"])
                        if roster.get("captured_utc") is not None
                        else None,
                    ),
                )
            )
    return result
