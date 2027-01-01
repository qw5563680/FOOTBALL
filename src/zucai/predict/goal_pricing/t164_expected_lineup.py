"""Monthly starting probabilities. Neither a player's score nor the result is a predictor."""

import hashlib
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import cached_property
from operator import itemgetter
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.special import expit

from zucai.predict.base import utc
from zucai.predict.goal_pricing.absence_history import SIDES
from zucai.predict.goal_pricing.same_level_form import competition_kind
from zucai.predict.goal_pricing.t263_on_pitch import (
    minutes_evidence,
    shape_evidence,
    video_evidence,
)

START = utc("2023-01-01T00:00:00Z")
FEATURES = (
    "s_anchor",
    "s_last",
    "w_all",
    "w_same",
    "has_same",
    "w_avail",
    "back",
    "m3",
    "tired",
    "rest_lt4",
    "rest_4_6",
    "slast_x_lt4",
    "slast_x_4_6",
    "slast_x_ge7",
    "age",
    "line_D",
    "line_M",
    "line_F",
    "line_n",
)
# Only a trial with the "roster" input has these. Every other fit keeps the columns above.
ROSTER_FEATURES = (
    "bench_last",
    "out_last",
    "out_two",
    "out_three",
    "s_when_named",
    "sent_off",
)
GROUPS = ("league", "uefa", "cup", "national_other")
WEIGHTS = tuple(0.7**k for k in range(10))
# Bit k means the game at distance k. Sum in exactly the original (newest
# first) order, even for a non-contiguous subset, never by subtraction.
_WEIGHT_SUM = tuple(
    sum(weight for k, weight in enumerate(WEIGHTS) if mask & (1 << k))
    for mask in range(1 << len(WEIGHTS))
)


def feature_names(roster):
    return (*FEATURES, *ROSTER_FEATURES) if roster else FEATURES


def model_group(league):
    kind = competition_kind(league)
    return kind if kind in GROUPS else "national_other"


@dataclass(slots=True)
class Game:
    kickoff: object
    league: str
    starters: tuple
    lines: dict
    minutes: dict
    missing: set
    names: dict | None = None
    bench: tuple = ()
    page: object = None
    side: int = 0

    @property
    def starter_positions(self):
        return tuple(self.lines.items())


def clear(games):
    return sum(len(r.lines) == 11 for r in games) >= 3


def candidates(games, kickoff, league, missing, positions):
    """Newest first. A skip in either denominator does not renumber older games."""
    kind = competition_kind(league)
    starts = {}
    lines = defaultdict(list)
    appeared = set()
    same = 0
    unavailable = {}
    age = []
    for k, g in enumerate(games):
        bit = 1 << k
        age.append((kickoff - g.kickoff).total_seconds() / 86400)
        same_kind = g.league == league if kind == "league" else competition_kind(g.league) == kind
        if same_kind:
            same |= bit
        for p in g.starters:
            starts[p] = starts.get(p, 0) | bit
            if line := g.lines.get(p):
                lines[p].append(line)
        appeared.update(p for p, n in g.minutes.items() if n > 0)
        for p in g.missing:
            unavailable[p] = unavailable.get(p, 0) | bit
    anchor = (same & -same) if same and kind == "league" else 1
    all_games = (1 << len(games)) - 1
    total = _WEIGHT_SUM[all_games]
    same_total = _WEIGHT_SUM[same]
    short, medium = age[0] < 4, 4 <= age[0] < 7
    pool = {}
    for p in sorted((appeared | starts.keys()).difference(missing or ())):
        if p in starts:
            votes = lines[p]
            if not votes:
                continue
            # At most ten votes. max takes the first (most recent) in a tie.
            line = max(votes, key=votes.count)
        else:
            line = positions.get(p)
        if line in ("G", "D", "M", "F"):
            pool[p] = line
    counts = Counter(pool.values())
    result = {}
    for p, line in pool.items():
        played = starts.get(p, 0)
        last = bool(played & 1)
        absent = unavailable.get(p, 0)
        available = all_games & ~absent
        avail = _WEIGHT_SUM[available]
        latest = (played & -played).bit_length() - 1
        result[p] = (
            line,
            [
                bool(played & anchor),
                last,
                _WEIGHT_SUM[played] / total,
                _WEIGHT_SUM[played & same] / same_total if same else 0,
                bool(same),
                _WEIGHT_SUM[played & available] / avail if avail else 0,
                bool(absent & 1),
                sum(g.minutes.get(p, 0) for g in games[:3]) / 270,
                short and games[0].minutes.get(p, 0) >= 60,
                short,
                medium,
                last and short,
                last and medium,
                last and age[0] >= 7,
                min(1.0, age[latest] / 120) if played else 1.0,
                line == "D",
                line == "M",
                line == "F",
                counts[line] / 10,
            ],
        )
    return result


def _roster_columns(player, games, sent_off):
    """Where a player was when he did not start. A page without a bench says nothing."""
    played = bench = out = 0
    for k, game in enumerate(games):
        if player in game.starters:
            played |= 1 << k
        elif game.bench:
            if player in game.bench:
                bench |= 1 << k
            else:
                out |= 1 << k
    named = _WEIGHT_SUM[played | bench]
    return [
        bool(bench & 1),
        bool(out & 1),
        out & 3 == 3,
        out & 7 == 7,
        _WEIGHT_SUM[played] / named if named else 0,
        player in sent_off,
    ]


def _sent_off(games, league):
    """A dismissal keeps a player out of the next match of the same competition only."""
    for game in games:
        if game.league == league:
            return game.page.sent_off[game.side] if game.page is not None else ()
    return ()


def _pool(games, kickoff, league, missing, positions, roster):
    pool = candidates(games, kickoff, league, missing, positions)
    if not roster:
        return pool
    sent_off = _sent_off(games, league)
    return {
        player: (line, [*values, *_roster_columns(player, games, sent_off)])
        for player, (line, values) in pool.items()
    }


def fit_logit(x, y):
    """Newton steps for summed binary cross entropy + ||slopes||² / 2."""
    design = np.column_stack((np.ones(len(y)), x))
    beta = np.zeros(design.shape[1])
    penalty = np.eye(len(beta))
    penalty[0, 0] = 0
    for _ in range(100):
        gradient = penalty @ beta
        hessian = penalty.copy()
        # Bound the working set even for a million candidate rows.
        for start in range(0, len(y), 8192):
            block = design[start : start + 8192]
            p = expit(block @ beta)
            gradient += block.T @ (p - y[start : start + len(p)])
            weighted = block * np.sqrt(p * (1 - p))[:, None]
            hessian += weighted.T @ weighted
        step = np.linalg.solve(hessian, gradient)
        beta -= step
        if np.max(np.abs(step)) < 1e-8:
            return beta
    raise ArithmeticError("首发把握逻辑回归未收敛")


def pick(ranked):
    ranked = sorted(ranked, key=lambda p: (-p["probability"], p["player_id"]))
    keepers = [p["player_id"] for p in ranked if p["line"] == "G"]
    outfield = [p["player_id"] for p in ranked if p["line"] != "G"]
    if not keepers:
        return [], "没有门将候选"
    if len(outfield) < 10:
        return [], "外场候选不足 10 人"
    return keepers[:1] + outfield[:10], None


def formation(lines):
    counts = Counter(lines)
    return "-".join(str(counts[k]) for k in "DMF") if sum(counts.values()) == 11 else None


def predict_lineup(
    games,
    kickoff,
    league,
    missing,
    positions,
    beta,
    *,
    details=True,
    save_design=None,
    roster=False,
    gone=frozenset(),
):
    """The nominal selection also supplies the on-pitch comparison without absences."""
    if not clear(games):
        return dict(reason="看得清的场不足")
    if beta is None:
        return dict(reason="学把握的样本不够")

    def rank(excluded):
        pool = _pool(games, kickoff, league, gone.union(excluded or ()), positions, roster)
        if not pool:
            return []
        features = np.asarray([values for _, values in pool.values()], dtype=float)
        if save_design is not None:
            save_design(tuple(pool), features)
        probabilities = expit(beta[0] + features @ beta[1:])
        return [
            dict(player_id=p, line=line, probability=float(prob))
            for (p, (line, _)), prob in zip(pool.items(), probabilities, strict=True)
        ]

    ranked = rank(missing)
    xi, reason = pick(ranked)
    lines = {p["player_id"]: p["line"] for p in ranked}
    result = dict(
        reason=reason, starters=xi, candidates=ranked, formation=formation(lines[p] for p in xi)
    )
    if details:
        nominal = pick(rank(()))[0] if missing else xi
        names = {}
        for game in reversed(games):
            names.update(game.names or {})
        for p in ranked:
            p["name"] = names.get(p["player_id"])
        result.update(
            without_missing=nominal,
            would_start=[p for p in nominal if p not in xi] if xi else [],
            replacements=[p for p in xi if p not in nominal],
            names={str(p): names.get(p) for p in set(nominal + xi)},
            previous=list(games[0].starters),
            returning=sorted(games[0].missing.difference(missing or (), gone)),
        )
    return result


def fit_group(samples):
    rows = sum(len(y) for _, _, y in samples)
    positive = sum(int(y.sum()) for _, _, y in samples)
    last = max((kickoff for kickoff, _, _ in samples), default=None)
    beta = None
    if positive >= 2000:
        beta = fit_logit(
            np.concatenate([x for _, x, _ in samples]), np.concatenate([y for _, _, y in samples])
        ).tolist()
    return dict(
        rows=rows,
        positive=positive,
        last_kickoff_utc=last.isoformat() if last is not None else None,
        coefficients=beta,
    )


def month_of(when):
    return when.normalize().replace(day=1)


class ExpectedLineups:
    """Point-in-time views of the existing player archive, one per fit clock.

    A label or a corrected roster can arrive months after kickoff. Index visibility
    events, then update just those samples before solving the next month. Training
    features always look back from the sample's kickoff, never the label clock.
    """

    roster = False
    # Whole event pages, month-start scores and transfers, read only for the added inputs.
    pitch = scores_at = transfers = None

    def __init__(
        self,
        players,
        rows,
        cutoff,
        positions,
        cache,
        position_cache,
        *,
        captured_only=False,
        roster=False,
        pitch=None,
        scores_at=None,
        transfers=None,
    ):
        self.players = players
        self.cutoff = cutoff
        self.positions = positions
        self.position_cache = position_cache
        self.captured_only = captured_only
        if pitch is not None:
            self.roster, self.pitch, self.scores_at = roster, pitch, scores_at
            self.pitch_receipts = {}
            self.transfers, self._played_before = transfers, {}
        # A new read of the archive gets a new token, even for the same path.
        # Only roll forward. Leave old readers their own tables on a reset.
        scope = players.cache_token, captured_only
        if cache.get("scope") != scope or cutoff < cache["cutoff"]:
            cache.update(scope=scope, rolling={})
        cache["cutoff"] = cutoff
        # models is the public record of this fold, including prior fits it
        # actually used. A partial month from another batch must not appear.
        self.models = {}
        self.teams = defaultdict(list)
        self._training = []
        self.events = None
        self.games = {}
        self._pending = {}
        self.used = set()
        self.learning_seconds = 0.0
        for row in players.snapshot_rows(rows, cutoff):
            ref = (row["kickoff_utc"], row, [])
            for side in SIDES:
                self.teams[row[f"{side}_id"]].append((ref, side))
            if ref[0] >= START:
                self._training.append(ref)
        for team in self.teams.values():
            team.sort(key=lambda item: (item[0][0], item[0][1]["match_id"]))

        # Keep valid completed months and a few cheap, shallow snapshots of
        # their samples. Later labels replace arrays, never mutate old ones.
        # An older reader may still be in use, so give it its own state.
        prior = cache["rolling"]
        fits = {
            t: item for t, item in prior.get("fits", {}).items() if item[0] == self.history_key(t)
        }
        snapshots = {t: data for t, data in prior.get("snapshots", {}).items() if t in fits}
        self.cache = cache["rolling"] = dict(fits=fits, snapshots=snapshots)
        latest = max(snapshots, default=None)
        self.samples = {group: {} for group in GROUPS}
        if latest is not None:
            self.cache["through"] = latest
            self.samples = {g: d.copy() for g, d in snapshots[latest].items()}

    @cached_property
    def _prefixes(self):
        """Fingerprint the fold inputs visible strictly before each query.

        Player observations, their clocks and links are fixed by cache_token.
        Result rows, their clocks, equivalents and roster events can change
        between two views of that very same archive.
        """
        events = []
        for history in self.teams.values():
            for (kickoff, row, _), side in history:
                if side != "home":
                    continue
                mid = row["match_id"]
                first = row["available_utc"].value
                identity = (
                    kickoff.value,
                    row["home_id"],
                    row["away_id"],
                    row["league"],
                    row.get("member_ids", ()),
                    row.get("result_equivalents", ()),
                )
                events.append((first, mid, "result", identity))
                for name in SIDES:
                    stamp = (row.get(name + "_absence") or {}).get("available_utc")
                    if stamp is not None and not pd.isna(stamp):
                        when = utc(stamp).value
                        if when > first:
                            events.append((when, mid, name, ()))
        digest = hashlib.sha256()
        times, prefixes = [], [digest.digest()]
        for event in sorted(events):
            digest.update(repr(event).encode())
            times.append(event[0])
            prefixes.append(digest.digest())
        return times, prefixes

    def history_key(self, at):
        times, prefixes = self._prefixes
        return prefixes[bisect_left(times, at.value)]

    def _versions(self, ref):
        # On a warm replay week the monthly models may all be known. In that
        # case resolve only the matches actually read for a team's history.
        _, row, stamps = ref
        if not stamps:
            stamps.extend(self._clocks(row))
        return stamps

    def _clocks(self, row):
        first = row["available_utc"]
        stamps = {first}
        for _, _, known in row.get("result_equivalents", ()):
            stamps.add(known)
        for match in self.players._members(row, self.cutoff):
            stamps.update(t for _, t in self.players._links.get(match, ()) if t is not None)
            for side in SIDES:
                records = self.players._records.get((match, side), ())
                stamps.update(r.effective for r in records if r.effective is not None)
                for fixture in {r.fixture for r in records if r.role != "player_stats"}:
                    stamps.update(
                        c.effective
                        for c in self.players._lineup_captures.get((fixture, side), ())
                        if c.effective is not None
                    )
            index = self.players._absences.indices.get(match)
            if index and not self.captured_only:
                for pages in (
                    self.players._absences.backfills,
                    self.players._absences.daily_backfills,
                ):
                    if page := pages.get(index["provider_fixture_id"]):
                        stamps.add(page.available)
        for side in SIDES:
            stamp = (row.get(f"{side}_absence") or {}).get("available_utc")
            if stamp is not None and not pd.isna(stamp):
                stamps.add(utc(stamp))
        if self.pitch is not None:
            stamps.update(self.pitch.clocks(self.players._members(row, self.cutoff)))
        return sorted(t for t in stamps if first <= t < self.cutoff)

    def _read(self, ref, at):
        kickoff, row, _ = ref
        key = (row["match_id"], bisect_left(self._versions(ref), at))
        if key not in self.games:
            members = self.players._members(row, at)
            missing, _ = self.players._absences.training_players(
                dict(row, member_ids=members), at, captured_only=self.captured_only
            )
            page = self.pitch.page(members, at) if self.pitch is not None else None
            games = {}
            for side, absent in zip(SIDES, missing, strict=True):
                lineup = self.players._lineup(members, side, at)
                apps = self.players._appearances(members, side, kickoff, at)
                xi = lineup.players if lineup else tuple(p.player for p in apps if p.starter)
                if len(xi) != 11:
                    continue
                lines = {p.player: p.position for p in apps if p.player in xi and p.position}
                if lineup:
                    lines.update(lineup.positions)
                games[side] = Game(
                    kickoff,
                    row["league"],
                    xi,
                    lines,
                    {p.player: p.minutes for p in apps},
                    set(absent or ()),
                    bench=lineup.bench if lineup else (),
                    page=page,
                    side=SIDES.index(side),
                )
            self.games[key] = games
        return self.games[key]

    def recent(self, team, at, *, names=False):
        games = []
        history = self.teams.get(team, ())
        i = bisect_left(history, at, key=lambda item: item[0][0])
        for j in range(i - 1, -1, -1):
            ref, side = history[j]
            if ref[1]["available_utc"] >= at:
                continue
            game = self._read(ref, at).get(side)
            if game is None:
                continue
            if names and game.names is None:
                members = self.players._members(ref[1], at)
                game.names = {}
                for stats in (True, False):
                    for row in self.players._available(members, side, at, player_stats=stats):
                        if row.name:
                            game.names[row.player] = row.name
            games.append(game)
            if len(games) == 10:
                break
        return games

    def _gone(self, team, at, games):
        """Men who have left this club can neither start for it nor be missed by it."""
        return frozenset() if self.transfers is None else self.transfers.gone(team, at, games)

    def _label_design(self, row, side, missing):
        kickoff = row["kickoff_utc"]
        team = row[f"{side}_id"]
        saved = self._pending.pop((row["match_id"], team), None)
        if saved is not None:
            when, league, excluded, lines, ids, x = saved
            if (
                when == kickoff
                and league == row["league"]
                and excluded == missing
                and lines is self.positions(month_of(kickoff))
            ):
                return ids, x
        games = self.recent(team, kickoff)
        if not clear(games):
            return None
        lines = self.positions(month_of(kickoff))
        absent = self._gone(team, kickoff, games).union(missing)
        pool = _pool(games, kickoff, row["league"], absent, lines, self.roster)
        if not pool:
            return None
        return tuple(pool), np.asarray([values for _, values in pool.values()], dtype=float)

    def _update(self, ref, until):
        kickoff, row, _ = ref
        actual = self._read(ref, until)
        samples = self.samples[model_group(row["league"])]
        for side in SIDES:
            key = kickoff, row["match_id"], side
            samples.pop(key, None)
            if side not in actual:
                continue
            label = actual[side]
            design = self._label_design(row, side, label.missing)
            if design is not None:
                ids, x = design
                y = np.asarray([p in label.starters for p in ids], dtype=float)
                samples[key] = (kickoff, x, y)

    def models_at(self, month):
        until = min(self.cutoff, month)
        if until not in self.models:
            fits = self.cache["fits"]
            if until in fits:
                self.models[until] = fits[until][1]
                return self.models[until]
            if self.events is None:
                self.events = sorted(
                    ((t, ref) for ref in self._training for t in self._versions(ref)),
                    key=itemgetter(0),
                )
            start = perf_counter()
            since = self.cache.get("through", START)
            previous = fits[since][1] if since in fits else self.models.get(since)
            if until < since:
                for sample in self.samples.values():
                    sample.clear()
                since = START
                previous = None
            begin = bisect_left(self.events, since, key=itemgetter(0))
            end = bisect_left(self.events, until, key=itemgetter(0))
            changes = {ref[1]["match_id"]: ref for _, ref in self.events[begin:end]}
            changed_groups = set()
            for ref in changes.values():
                self._update(ref, until)
                changed_groups.add(model_group(ref[1]["league"]))
            self.cache["through"] = until
            self.models[until] = {
                group: (
                    previous[group]
                    if previous is not None and group not in changed_groups
                    else fit_group([data[key] for key in sorted(data)])
                )
                for group, data in self.samples.items()
            }
            if until == month_of(until):
                fits[until] = self.history_key(until), self.models[until]
                snapshots = self.cache["snapshots"]
                snapshots[until] = {g: d.copy() for g, d in self.samples.items()}
                if len(snapshots) > 4:
                    del snapshots[min(snapshots)]
            self.learning_seconds += perf_counter() - start
        return self.models[until]

    def receipts(self):
        receipt = dict(
            fields=["intercept", *feature_names(self.roster)],
            months={
                month.isoformat(): dict(
                    cutoff_utc=min(month, self.cutoff).isoformat(), groups=self.models_at(month)
                )
                for month in sorted(self.used)
            },
        )
        if self.pitch is not None:
            receipt["on_pitch"] = dict(sorted(self.pitch_receipts.items()))
        if self.transfers is not None:
            receipt["transfers"] = self.transfers.receipt
        return receipt

    def predict(self, target, team, at, missing, positions, *, details=True):
        games = self.recent(team, min(at, target["kickoff_utc"]), names=details)
        return self._predict(target, team, at, games, missing, positions, details)

    def _predict(self, target, team, at, games, missing, positions, details):
        kickoff = target["kickoff_utc"]
        month = month_of(kickoff)
        if details:
            self.used.add(month)
        group = model_group(target["league"])
        beta = self.models_at(month)[group]["coefficients"]

        def save_design(ids, x):
            # Only pre-kickoff X flows forward to the later label join. Never
            # borrow a label, a probability, or a design from another fold.
            if len(self._pending) >= 4096:
                self._pending.clear()
            self._pending[target["match_id"], team] = (
                kickoff,
                target["league"],
                frozenset(missing or ()),
                positions,
                ids,
                x,
            )

        result = predict_lineup(
            games,
            kickoff,
            target["league"],
            missing,
            positions,
            beta,
            details=details,
            save_design=save_design if not details and at == kickoff else None,
            roster=self.roster,
            gone=self._gone(team, min(at, kickoff), games),
        )
        result.update(month=month.isoformat(), group=group)
        return result

    def remember_positions(self, month, positions):
        self.position_cache.setdefault(month, positions)

    def evidence(self, target, team, at, missing, lineup, squads, absence, *, details):
        recent = None
        if lineup:
            expected = dict(
                source="official",
                starters=list(lineup.players),
                reason=None,
                formation=formation(dict(lineup.positions).values()),
            )
            positions = lineup.positions
        else:
            recent = self.recent(team, min(at, target["kickoff_utc"]), names=details)
            expected = self._predict(
                target, team, at, recent, missing, squads.player_positions, details
            )
            expected["source"] = "unavailable" if expected["reason"] else "predicted"
            positions = tuple((p["player_id"], p["line"]) for p in expected.get("candidates", ()))
        expected["roster_known"] = missing is not None
        xi = expected.get("starters", ())
        attack = defense = imputed = None
        count = 0
        if xi and (missing is not None or details):
            if recent is None or at > target["kickoff_utc"]:
                recent = self.recent(team, at)
            typical, count = squads.recent_strength(team, reversed(recent))
            current, imputed = squads.lineup_strength(team, xi, positions=positions)
            if typical is not None and current is not None:
                expected["strength_delta"] = [
                    float(a - b) for a, b in zip(current, typical, strict=True)
                ]
                if missing is not None:
                    attack, defense = expected["strength_delta"]
        slot = dict(
            expected_lineup=expected,
            lineup_official=lineup is not None,
            lineup_attack_delta=attack,
            lineup_defense_delta=defense,
            lineup_evidence=dict(lineup.evidence, typical_matches=count) if lineup else None,
            lineup_players_n=len(xi) or None,
            lineup_imputed_players_n=imputed,
            absence_attack=None,
            absence_defense=None,
            absence_players=None,
            absence_players_n=len(missing) if missing is not None else None,
            absence_evidence=absence,
        )
        if self.pitch is not None:
            when = min(at, target["kickoff_utc"])
            if recent is None:
                recent = self.recent(team, when)
            gone = self._gone(team, when, recent)
            absent = None if missing is None else set(missing) - gone
            scores, usual = self.scores_at(squads.cutoff), squads.teams.get(team, ())
            slot["extras"] = dict(
                **scores.evidence(team, xi, recent, usual),
                **shape_evidence(recent),
                **video_evidence(recent, scores.video_leagues),
                **minutes_evidence(absent, recent),
            )
            if self.transfers is not None:
                moved, who = self.transfers.evidence(
                    team, when, recent, gone, missing, self.recent, self._played_before
                )
                slot["extras"].update(moved)
                if details:
                    slot["transfers"] = who
            if details:
                self.pitch_receipts[squads.cutoff.isoformat()] = scores.receipt
                # The eleven without the roster. Predictions that leave absences out read it.
                nominal = expected.get("without_missing", xi) if xi else xi
                plain = scores.evidence(team, nominal, recent, usual)
                slot["extras"].update(
                    nominal_attack=plain["today_attack"], nominal_defense=plain["today_defense"]
                )
        return slot


def validate_models(receipt, rows, cutoff, *, roster=False):
    predicted = [row for row in rows if row.get("status") == "predicted"]
    if not predicted and receipt is None:
        return
    fields = ["intercept", *feature_names(roster)]
    if not isinstance(receipt, dict) or receipt.get("fields") != fields:
        raise ValueError("猜首发把握模型字段缺失")
    months = receipt["months"]
    for month, entry in months.items():
        at = utc(entry["cutoff_utc"])
        if at != min(utc(month), cutoff) or set(entry["groups"]) != set(GROUPS):
            raise ValueError("猜首发把握模型的截点或组别不符")
        for group in entry["groups"].values():
            beta = group["coefficients"]
            if (
                not 0 <= group["positive"] <= group["rows"]
                or (group["positive"] >= 2000) != (beta is not None)
                or (beta is not None and (len(beta) != len(fields) or not np.isfinite(beta).all()))
                or (group["last_kickoff_utc"] and utc(group["last_kickoff_utc"]) >= at)
            ):
                raise ValueError("猜首发把握模型样本或系数无效")
    if any(utc(month) > cutoff for month in receipt.get("on_pitch", ())):
        raise ValueError("在场攻防分的月份晚于截点")
    for row in predicted:
        for side in SIDES:
            info = row["t164_inputs"]["personnel"][side]["expected_lineup"]
            if info["source"] != "official" and (
                info["month"] not in months or info["group"] not in GROUPS
            ):
                raise ValueError("预测缺少对应的首发把握模型")
