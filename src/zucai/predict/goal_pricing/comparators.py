"""Repeat the project model fits at the goal-pricing replay's weekly cutoffs."""

from collections import Counter
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import aliased

from zucai.models import Match, Team
from zucai.predict.backtest import read_archive_evidence, read_history
from zucai.predict.base import allows_fixture_source, utc
from zucai.predict.command import parse_cutoff
from zucai.predict.dixon_coles import DixonColes
from zucai.predict.experiments.parallel import SOT_LEAGUES
from zucai.predict.experiments.shots_data import CONSERVATIVE, ShotHistory
from zucai.predict.experiments.shots_replay import (
    MODEL_NAME,
    MODEL_VERSION,
    _replay_league,
    _season_parameters,
)
from zucai.predict.hafu_share import MIN_HT_MATCHES, share_from_rows
from zucai.predict.national_teams import NATIONAL_TRAINING, read_national_history
from zucai.predict.parameters import read_parameters, training_profile
from zucai.predict.pooled import (
    POOL,
    SOURCES,
    configuration,
    configured_targets,
    default_scope,
    fitting_history,
)
from zucai.predict.seasons import season_for


def _timestamp(value):
    return parse_cutoff(value) if isinstance(value, str) else utc(value)


def _identity(row):
    return row["league"], row["home_id"], row["away_id"], utc(row["kickoff_utc"])


def _members(row):
    return {row["match_id"], *row.get("member_ids", ())}


def _fit_parameters(route, entry, kickoff, cutoff):
    if entry.get("selection_method") == "fixed_untuned" or (
        entry.get("selection_as_of_utc") and utc(entry["selection_as_of_utc"]) <= cutoff
    ):
        return float(entry["half_life_days"]), bool(entry.get("draw_calibration", False))
    season = season_for(kickoff, route)
    windows = entry.get("evaluation_windows", ())
    if route in {"日职", "JPN"} and season == "2026T":
        windows = [
            {**window, "validation_season": "2026T"}
            if window["validation_season"] == "2026"
            else window
            for window in windows
        ]
    # Do not consult a recent parameter if it was selected after this forecast.
    parameters = _season_parameters(
        {
            "evaluation_windows": [
                window for window in windows if utc(window["selection_as_of_utc"]) <= cutoff
            ]
        },
        route,
        season,
    )
    return parameters["half_life_days"], parameters["draw_calibration"]


def _formal_half_share(history, cutoff, *, pooled):
    fit_rows, _ = fitting_history(history, cutoff, pooled=pooled)
    share = share_from_rows(fit_rows.to_dict("records"))
    if share is None or share["ht_matches"] < MIN_HT_MATCHES or not 0 < share["share"] < 1:
        return None
    return dict(tier="pool" if pooled else "league", **share)


class Comparators:
    """Formal and T130 grids in the same fixture, side orientation and fold."""

    def __init__(self, session, database, as_of, since, params_file=None):
        self.session = session
        paths = session.connection().exec_driver_sql("PRAGMA database_list").mappings()
        main = next((entry["file"] for entry in paths if entry["name"] == "main"), "")
        if not main or not Path(database).samefile(main):
            raise ValueError("基线和新模型须读取同一个 SQLite 副本")
        self.end, self.start = _timestamp(as_of), _timestamp(since)
        if self.start >= self.end:
            raise ValueError("基线回放的起点须早于结束截点")
        config, digest = read_parameters(params_file)
        self.entries = {
            league: training_profile(league, entry, params_file)
            for league, entry in config["leagues"].items()
        }
        self.routes = configured_targets(config["leagues"])
        self.pools = {name: configuration(name, entry) for name, entry in self.entries.items()}
        self.archive_evidence = read_archive_evidence(session)
        self.shots_leagues = tuple(
            league for league in SOT_LEAGUES if self.entries.get(league, {}).get("sources")
        )
        self.metadata = {
            "params_sha256": digest,
            "shots_model": MODEL_NAME,
            "shots_version": MODEL_VERSION,
            "shots_policy": CONSERVATIVE,
            "shots_leagues": list(self.shots_leagues),
            "shots_window": [self.start.isoformat(), self.end.isoformat()],
            "shots_scope": "T130 原周折拟合与矩阵平均算法在本轮留出窗口重放",
            "formal_half_full_time": "原周折口径：从正式拟合样本取占比，至少 300 场半场比分",
        }
        self._histories = {}
        self._shots = None
        self._shots_rows = {}
        self._shots_failures = {}

    def _history(self, route, cutoff=None):
        entry, pool = self.entries[route], self.pools[route]
        national = bool(entry.get(NATIONAL_TRAINING))
        source = ",".join(entry["sources"])
        leagues = None
        if pool:
            leagues = pool["training_leagues"]
            if leagues is None:
                leagues = default_scope(
                    self.session,
                    [league for league, configured in self.pools.items() if configured is None],
                    as_of=cutoff,
                    targets=pool["leagues"],
                )
        key = route, tuple(leagues or ())
        if key not in self._histories:
            if national:
                history = read_national_history(self.session, source)
            else:
                history = read_history(
                    self.session,
                    route,
                    source,
                    training_leagues=leagues,
                    source_selection="cutoff" if pool and route != POOL else None,
                    archive_evidence=self.archive_evidence,
                )
                if pool:
                    history.attrs["prediction_leagues"] = pool["leagues"]
                    if route != POOL:
                        history.attrs["pool_name"] = route
            self._histories[key] = history
        return self._histories[key]

    def _load_shots(self, league):
        if league in self._shots_rows:
            return self._shots_rows[league]
        if self._shots is None:
            self._shots = ShotHistory(self.session, leagues=self.shots_leagues)
        try:
            history = self._history(league)
            rows = _replay_league(
                history, self._shots, league, self.entries[league], self.start, self.end
            )
            selected = {}
            for row in rows:
                if row["policy"] != CONSERVATIVE:
                    continue
                if row["match_id"] in selected:
                    raise ValueError(f"同一场次的 T130 矩阵重复：{row['match_id']}")
                selected[row["match_id"]] = row
        except ValueError as exc:
            selected = {}
            self._shots_failures[league] = f"shots_replay_failed: {exc}"
        self._shots_rows[league] = selected
        return selected

    def _fixtures(self, membership):
        home, away = aliased(Team), aliased(Team)
        ordered = sorted(membership)
        rows = {}
        for offset in range(0, len(ordered), 500):
            query = (
                select(
                    Match.match_id,
                    Match.source,
                    Match.league,
                    Match.kickoff_utc,
                    Match.home_team_id.label("home_id"),
                    Match.away_team_id.label("away_id"),
                    home.name.label("home"),
                    away.name.label("away"),
                )
                .select_from(Match)
                .join(home, home.id == Match.home_team_id)
                .join(away, away.id == Match.away_team_id)
                .where(Match.match_id.in_(ordered[offset : offset + 500]))
            )
            rows.update((row["match_id"], row) for row in self.session.execute(query).mappings())
        return rows

    def _team_grid(self, fitted, cutoff, fixture, candidates):
        route = self.routes.get(fixture["league"])
        if route is None:
            return None, "unconfigured_league", None
        if not candidates:
            return None, "fixture_identity_mismatch", None
        entry = self.entries[route]
        parameters = _fit_parameters(route, entry, fixture["kickoff_utc"], cutoff)
        key = route, parameters
        if key not in fitted:
            try:
                pooled = bool(entry.get(NATIONAL_TRAINING) or self.pools[route])
                history = self._history(route, cutoff)
                fitted[key] = (
                    DixonColes(
                        parameters[0],
                        pooled=pooled,
                        unknown_team_prior=route != "欧国联",
                        draw_calibration=parameters[1],
                    ).fit(history, as_of=cutoff),
                    None,
                    _formal_half_share(history, cutoff, pooled=pooled),
                )
            except ValueError as exc:
                fitted[key] = (None, f"formal_fit_failed: {exc}", None)
        model, reason, share = fitted[key]
        if model is None:
            return None, reason, None
        source_order = {source: i for i, source in enumerate(SOURCES)}
        permitted = [row for row in candidates if allows_fixture_source(model, row["source"])]
        if not permitted:
            return None, "formal_source_not_registered", None
        selected = min(
            permitted,
            key=lambda row: (
                row["match_id"] != fixture["match_id"],
                source_order.get(row["source"], len(source_order)),
                row["match_id"],
            ),
        )
        try:
            return model.predict_with_metadata(selected, as_of=cutoff)[0].tolist(), None, share
        except ValueError as exc:
            return None, f"formal_prediction_failed: {exc}", None

    def _shots_grid(self, cutoff, fixture, candidates, member_ids):
        league = fixture["league"]
        if league not in self.shots_leagues:
            return None, "unsupported_shots_league"
        rows = self._load_shots(league)
        if league in self._shots_failures:
            return None, self._shots_failures[league]
        same_fixture = {r["match_id"] for r in candidates}
        found = [rows[key] for key in sorted(member_ids & rows.keys())]
        matched = [
            row
            for row in found
            if row["match_id"] in same_fixture
            and row["league"] == league
            and utc(row["kickoff_utc"]) == utc(fixture["kickoff_utc"])
        ]
        if not matched:
            return None, "fixture_identity_mismatch" if found else "shots_fixture_unavailable"
        if len(matched) != 1:
            return None, "ambiguous_shots_pair"
        row = matched[0]
        if utc(row["cutoff_utc"]) != cutoff:
            return None, "shots_cutoff_mismatch"
        grid = row["candidate_score_matrix"]
        return grid, None if grid is not None else row.get("reason") or "shots_grid_unavailable"

    def grids(self, cutoff, fixtures):
        cutoff = _timestamp(cutoff)
        fixtures = list(fixtures)
        groups = [_members(row) for row in fixtures]
        repeat_count = Counter(member for group in groups for member in group)
        archived = self._fixtures(repeat_count)
        fitted = {}
        outputs = {}
        for fixture, group in zip(fixtures, groups, strict=True):
            match_id = fixture["match_id"]
            if match_id in outputs:
                raise ValueError(f"基线目标比赛编号重复：{match_id}")
            if any(repeat_count[member] != 1 for member in group):
                reason = "ambiguous_shared_membership"
                outputs[match_id] = dict(
                    team=None,
                    shots=None,
                    team_reason=reason,
                    shots_reason=reason,
                    team_half_share=None,
                )
                continue
            expected = _identity(fixture)
            candidates = [
                archived[key]
                for key in sorted(group & archived.keys())
                if _identity(archived[key]) == expected
            ]
            team, team_reason, half_share = self._team_grid(fitted, cutoff, fixture, candidates)
            shots, shots_reason = self._shots_grid(cutoff, fixture, candidates, group)
            outputs[match_id] = dict(
                team=team,
                shots=shots,
                team_reason=team_reason,
                shots_reason=shots_reason,
                team_half_share=half_share,
            )
        return outputs
