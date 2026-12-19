"""Dixon–Coles wrapper for penaltyblog 1.13.1 (MIT)."""

import pickle
from collections.abc import Mapping
from copy import deepcopy
from datetime import datetime
from math import isfinite, log
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Self

import numpy as np
import pandas as pd

from zucai.predict.base import (
    Model,
    allows_fixture_source,
    availability_sources,
    model_sources,
    utc,
)
from zucai.predict.calibration import fit_draw_offset
from zucai.predict.national_teams import NATIONAL_SELECTION, NATIONAL_TRAINING, NATIONS
from zucai.predict.placeholder_overlaps import screen_training_overlaps
from zucai.predict.pooled import POOL, fitting_history
from zucai.predict.pooled_fit import FITTING_METHOD, fit_pooled_engine
from zucai.result_source_links import _canonical_team

POOL_LEAGUE_LOOKBACK = pd.Timedelta(days=365)
POOL_MIN_LEAGUE_DAYS = 10


class InsufficientHistory(ValueError):
    """No defensible estimate for this population or fixture."""


class InsufficientLeagueHistory(InsufficientHistory):
    """A known cup team lacks the required recent league history."""


class DisconnectedPoolTeam(InsufficientHistory):
    """A league team belongs to a different component of the cup pool."""


def _recent_league_days(eligible, cutoff, targets):
    league_rows = eligible.loc[
        ~eligible.league.isin(targets) & (eligible.kickoff_utc >= cutoff - POOL_LEAGUE_LOOKBACK)
    ]
    appearances = pd.concat(
        [
            league_rows[[side, "kickoff_utc"]].rename(columns={side: "team"})
            for side in ("home", "away")
        ],
        ignore_index=True,
    )
    # The latest kickoff on a UTC day determines when that day expires for a later prediction.
    days = appearances.groupby(["team", appearances.kickoff_utc.dt.normalize()]).kickoff_utc.max()
    return days.groupby(level=0).agg(tuple).to_dict()


class DixonColes(Model):
    def __init__(
        self,
        half_life_days: float = 90,
        *,
        unknown_team_prior=True,
        draw_calibration=False,
        pooled=False,
    ):
        if not isfinite(half_life_days) or half_life_days <= 0:
            raise ValueError("半衰期必须是正数")
        self.half_life_days = half_life_days
        self.unknown_team_prior = unknown_team_prior
        self.draw_calibration = draw_calibration
        self.pooled = pooled
        if pooled:
            self.prediction_leagues = ["欧冠", "欧罗巴", "欧协联"]
        self.engine = None

    def fit(self, history: pd.DataFrame, *, as_of: datetime) -> Self:
        # Goal-pricing batches share the report code without running Dixon–Coles.
        from penaltyblog.models import DixonColesGoalModel, dixon_coles_weights

        cutoff = utc(as_of)
        pooled = getattr(self, "pooled", False)
        national = history.attrs.get(NATIONAL_TRAINING)
        if national and not pooled:
            raise ValueError("国家队训练须使用合并拟合")
        if not pooled and history.league.nunique() > 1:
            raise ValueError("每个模型须指定一个联赛，不能混合多个联赛")
        sources = model_sources(
            {"sources": history.attrs.get("sources", sorted(history.source.unique()))}
        )
        if not history.source.isin(sources).all():
            raise ValueError("历史数据来源超出显式选择的来源范围")
        if not history.attrs.get("linked_source_selection"):
            screen_training_overlaps(history)
        eligible, pool = fitting_history(history, cutoff, pooled=pooled)
        teams = set(eligible.home) | set(eligible.away)
        if len(teams) < 2 or len(eligible) < 2 * len(teams) + 1:
            raise InsufficientHistory("截点前可用赛果不足以拟合球队参数")
        scores = eligible[["home_goals", "away_goals"]].to_numpy(dtype=float)
        if (
            not np.isfinite(scores).all()
            or (scores < 0).any()
            or (scores != np.floor(scores)).any()
            or (eligible.home == eligible.away).any()
        ):
            raise ValueError("无效的常规时间赛果或主客队")
        # Calendar-day decay matches the documented public acceptance fixture.
        weights = dixon_coles_weights(
            eligible.kickoff_utc.dt.normalize(),
            xi=log(2) / self.half_life_days,
            base_date=cutoff.normalize(),
        )
        engine = DixonColesGoalModel(
            eligible.home_goals, eligible.away_goals, eligible.home, eligible.away, weights=weights
        )
        if national or (pooled and eligible.league.nunique() > 1):
            diagnostics = fit_pooled_engine(engine)
            fitting_method = FITTING_METHOD
        else:
            # Preserve upstream arithmetic for domestic and single-league pooled fits.
            engine.fit()
            if getattr(self, "pooled", False):
                fitting_method = "penaltyblog_slsqp"
                diagnostics = dict(
                    optimizer="SLSQP",
                    gradient="penaltyblog",
                    initialization="penaltyblog_default",
                    maxiter=1000,
                    ftol=1e-6,
                    success=bool(engine._res.success),
                    iterations=int(engine._res.nit),
                )
        if not np.isfinite(engine.loglikelihood):
            raise ValueError("拟合未得到有限的对数似然")
        self.engine, self.teams = engine, teams
        if getattr(self, "pooled", False):
            self.fitting_method = fitting_method
            self.solver_diagnostics = diagnostics
        params = engine.get_params()
        attack = np.sort([params[f"attack_{team}"] for team in teams])
        defence = np.sort([params[f"defence_{team}"] for team in teams])
        count = max(1, int(np.ceil(len(teams) / 4)))
        # Weak attack and weak defence, each halfway back to the league mean.
        # Higher log defence means more goals conceded in penaltyblog.
        self.prior_parameters = {
            "attack": float((attack[:count].mean() + attack.mean()) / 2),
            "defence": float((defence[-count:].mean() + defence.mean()) / 2),
            "method": "weakest_quartile_half_shrinkage",
        }
        self.draw_offset = 0.0
        self.calibration_training_rows = 0
        self.calibration_skipped_training_rows = 0
        if self.draw_calibration:
            self._fit_draw_calibration(eligible, weights)
        self.as_of, self.training_rows = cutoff, len(eligible)
        provenance = availability_sources(eligible)
        self.assumed_training_rows = int((provenance == "assumed").sum())
        self.assumed_training_share = self.assumed_training_rows / self.training_rows
        self.replayed_training_rows = int((provenance == "replayed").sum())
        self.replayed_training_share = self.replayed_training_rows / self.training_rows
        # Only the training command can associate a walk-forward evaluation with this artifact.
        self.replayed_eval_share = None
        self.replay_delay = history.attrs.get("replay_delay")
        self.availability_basis = (
            "replayed"
            if self.replayed_training_rows
            else "strict"
            if provenance.isin(("published", "captured")).all()
            else "mixed"
        )
        self.latest_available = eligible.available_utc.max()
        self.league = "欧战" if getattr(self, "pooled", False) else eligible.league.iloc[0]
        if national:
            self.league = NATIONS
            self.prediction_leagues = [NATIONS]
            self.unknown_team_prior = False
            self.national_team_training = national
            self.national_training_selection = eligible.attrs[NATIONAL_SELECTION]
            self.national_training_scope_sha256 = history.attrs["national_training_scope_sha256"]
        else:
            self.__dict__.pop(NATIONAL_TRAINING, None)
            self.__dict__.pop(NATIONAL_SELECTION, None)
            self.__dict__.pop("national_training_scope_sha256", None)
        if pool:
            self.league = history.attrs["pool_name"]
            self.prediction_leagues = pool["leagues"]
            self.unknown_team_prior = False
            self.recent_league_days = _recent_league_days(eligible, cutoff, self.prediction_leagues)
            self.cup_training_selection = eligible.attrs["cup_training_selection"]
            self.league_rows_before_component = eligible.attrs["league_rows_before_component"]
            self.cup_only_teams = eligible.attrs["cup_only_teams"]
        else:
            self.__dict__.pop("recent_league_days", None)
            self.__dict__.pop("cup_training_selection", None)
            self.__dict__.pop("league_rows_before_component", None)
            self.__dict__.pop("cup_only_teams", None)
        if getattr(self, "pooled", False):
            self.training_leagues = {
                league: int(count)
                for league, count in eligible.league.value_counts().sort_index().items()
            }
            self.training_league_scope = sorted(
                set(history.attrs.get("training_leagues", self.training_leagues))
            )
            appearances = pd.concat(
                [
                    eligible[["league", "home"]].rename(columns={"home": "team"}),
                    eligible[["league", "away"]].rename(columns={"away": "team"}),
                ],
                ignore_index=True,
            )
            self.team_training_leagues = {
                team: {
                    league: int(count)
                    for league, count in group.league.value_counts().sort_index().items()
                }
                for team, group in appearances.groupby("team", sort=True)
            }
        # sources is the selected corpus, including sources without eligible rows.
        self.sources = sources
        self.training_source_counts = {
            source: int(count)
            for source, count in eligible.source.value_counts().sort_index().items()
        }
        return self

    def predict_score_matrix(self, row: Mapping, *, as_of=None) -> np.ndarray:
        return self.predict_with_metadata(row, as_of=as_of)[0]

    def predict_with_metadata(self, row: Mapping, *, as_of=None) -> tuple[np.ndarray, dict]:
        if self.engine is None:
            raise ValueError("请先训练或载入模型")
        kickoff = utc(row["kickoff_utc"])
        if kickoff <= self.as_of:
            raise ValueError("模型截点必须早于开球")
        sfc_only = row.get("sfc_only") is True
        national = getattr(self, NATIONAL_TRAINING, None)
        configured_pool = getattr(self, "pooled", False) and self.league != POOL and not national
        if (configured_pool or national) and row.get("league") not in self.prediction_leagues:
            raise ValueError(f"该赛事不在{self.league}的目标赛事内")
        if (
            not getattr(self, "pooled", False) and row.get("league", self.league) != self.league
        ) or (
            "source" in row and not allows_fixture_source(self, row["source"], sfc_only=sfc_only)
        ):
            raise ValueError("联赛或数据来源与模型不一致")
        home, away = row["home"], row["away"]
        # An opaque provider label can have a fit in older artifacts. SFC-only
        # rows still use the existing prior for that side until its identity is known.
        force_home = sfc_only and not _canonical_team(home)
        force_away = sfc_only and not _canonical_team(away)
        home_unknown = force_home or home not in self.teams
        away_unknown = force_away or away not in self.teams
        unknown = home_unknown or away_unknown
        if unknown and configured_pool:
            excluded = getattr(self, "cup_training_selection", {}).get("excluded_teams", ())
            disconnected = [team for team in (home, away) if team in excluded]
            if disconnected:
                raise DisconnectedPoolTeam(
                    f"{'、'.join(disconnected)}与本池其他球队没有交手记录，暂时评不出相对强弱"
                )
            cup_only = getattr(self, "cup_only_teams", ())
            if (
                force_home
                or force_away
                or any(team not in self.teams and team not in cup_only for team in (home, away))
            ):
                raise InsufficientHistory(
                    f"{self.league} 缺少球队已核实的对阵连接：{home} / {away}"
                )
        elif unknown and not getattr(self, "unknown_team_prior", False):
            raise InsufficientHistory(f"模型缺少球队历史记录：{home} / {away}")
        if home == away:
            raise ValueError("主客队不能相同")
        if configured_pool:
            cutoff = self.as_of if as_of is None else utc(as_of)
            if not self.as_of <= cutoff < kickoff:
                raise ValueError("预测截点须不早于模型截点且早于开球")
            if not hasattr(self, "recent_league_days"):
                raise InsufficientLeagueHistory(f"{self.league} 模型缺少近一年联赛记录，须重新训练")
            start = cutoff - POOL_LEAGUE_LOOKBACK
            thin = [
                team
                for team in (home, away)
                if sum(day >= start for day in self.recent_league_days.get(team, ()))
                < POOL_MIN_LEAGUE_DAYS
            ]
            if thin:
                raise InsufficientLeagueHistory(
                    f"{'、'.join(thin)}近一年的联赛比赛不足 {POOL_MIN_LEAGUE_DAYS} 场"
                )
        raw, guard = self._guarded_grid(home, away, force_prior=(force_home, force_away))
        if not unknown and not guard["rho_clipped"]:
            # Keep the exact upstream path for unaffected known-team predictions.
            raw = self.engine.predict(home, away, max_goals=15, normalize=False).grid[:10, :10]
        retained = float(raw.sum())
        if (
            raw.shape != (10, 10)
            or not np.isfinite(raw).all()
            or raw.min() < 0
            or not 0 < retained <= 1 + 1e-9
        ):
            raise ValueError("拟合参数未产生有效的比分概率矩阵")
        matrix = raw / retained
        if getattr(self, "draw_calibration", False):
            matrix[np.diag_indices(10)] *= np.exp(self.draw_offset)
            matrix /= matrix.sum()
        metadata = {
            "draw_calibration": getattr(self, "draw_calibration", False),
            "draw_offset": getattr(self, "draw_offset", 0.0),
            "calibration_training_rows": getattr(self, "calibration_training_rows", 0),
            "calibration_skipped_training_rows": getattr(
                self, "calibration_skipped_training_rows", 0
            ),
            "unknown_team_prior": unknown,
            "home_unknown_team": home_unknown,
            "away_unknown_team": away_unknown,
            "prior_method": self.prior_parameters["method"] if unknown else None,
            "prior_rho_clipped": unknown and guard["rho_clipped"],
            **guard,
            "half_life_days": self.half_life_days,
            "parameter_source": getattr(self, "parameter_source", "explicit"),
            "as_of_utc": self.as_of.isoformat(),
            "last_available_utc": self.latest_available.isoformat(),
            "training_games": self.training_rows,
            "training_source_counts": getattr(self, "training_source_counts", None),
            "assumed_training_share": getattr(self, "assumed_training_share", None),
            "replayed_training_share": getattr(self, "replayed_training_share", 0.0),
            "replayed_eval_share": getattr(self, "replayed_eval_share", None),
            "replay_delay": getattr(self, "replay_delay", None),
            "availability_basis": getattr(self, "availability_basis", "unknown"),
            "excluded_score_mass": max(0.0, 1.0 - retained),
        }
        if getattr(self, "pooled", False):
            metadata.update(
                pooled=True,
                fitting_method=getattr(self, "fitting_method", "legacy_penaltyblog_slsqp"),
                solver_diagnostics=deepcopy(getattr(self, "solver_diagnostics", None)),
                training_leagues=dict(self.training_leagues),
                home_training_leagues=dict(self.team_training_leagues.get(home, {})),
                away_training_leagues=dict(self.team_training_leagues.get(away, {})),
                home_advantage=float(self.engine.get_params()["home_advantage"]),
            )
        if national:
            metadata.update(
                national_team_training=national,
                national_training_scope_sha256=self.national_training_scope_sha256,
                model_label="国家队模型",
            )
        return matrix, metadata

    def _fit_draw_calibration(self, eligible, weights):
        probabilities, outcomes, sample_weights = [], [], []
        pairs = {}
        for row, weight in zip(eligible.itertuples(), weights, strict=True):
            key = row.home, row.away
            if key not in pairs:
                try:
                    raw = self.engine.predict(*key, max_goals=15, normalize=False).grid[:10, :10]
                    pairs[key] = (
                        float(np.trace(raw) / raw.sum())
                        if np.isfinite(raw).all() and raw.min() >= 0 and raw.sum() > 0
                        else None
                    )
                except ValueError:
                    pairs[key] = None
            probability = pairs[key]
            if probability is not None:
                probabilities.append(probability)
                outcomes.append(row.home_goals == row.away_goals)
                sample_weights.append(weight)
        self.draw_offset = fit_draw_offset(probabilities, outcomes, sample_weights)
        self.calibration_training_rows = len(probabilities)
        self.calibration_skipped_training_rows = len(eligible) - len(probabilities)

    def team_strengths(self, home, away, *, sfc_only=False):
        """Both sides' fitted attack and defence against the model's average team.

        Index 100 is the average of the fitted teams; a higher number is the stronger side
        of that skill (more goals scored / fewer conceded). Expected goals are the fixture's
        own scoring rates from the same parameters as the forecast. A side the fit has not
        seen carries the default-strength prior and is marked.
        """
        from penaltyblog.models.probabilities import compute_dixon_coles_probabilities

        params = self.engine.get_params()
        prior = getattr(self, "prior_parameters", {})
        fitted = sorted(self.teams)
        mean_attack = float(np.mean([params[f"attack_{team}"] for team in fitted]))
        mean_defence = float(np.mean([params[f"defence_{team}"] for team in fitted]))

        def side(team):
            known = f"attack_{team}" in params and (not sfc_only or _canonical_team(team))
            attack = float(params[f"attack_{team}"] if known else prior["attack"])
            defence = float(params[f"defence_{team}"] if known else prior["defence"])
            return attack, defence, known

        home_attack, home_defence, home_known = side(home)
        away_attack, away_defence, away_known = side(away)
        grid = np.empty(15 * 15, dtype=np.float64)
        home_rate, away_rate = np.empty(1), np.empty(1)
        compute_dixon_coles_probabilities(
            home_attack,
            away_attack,
            home_defence,
            away_defence,
            float(params["home_advantage"]),
            0.0,
            15,
            grid,
            home_rate,
            away_rate,
        )
        values = dict(
            method="dixon_coles_relative_to_fitted_average",
            home_attack_index=100 * float(np.exp(home_attack - mean_attack)),
            # penaltyblog's defence parameter grows with goals conceded: invert it.
            home_defence_index=100 * float(np.exp(mean_defence - home_defence)),
            away_attack_index=100 * float(np.exp(away_attack - mean_attack)),
            away_defence_index=100 * float(np.exp(mean_defence - away_defence)),
            home_expected_goals=float(home_rate[0]),
            away_expected_goals=float(away_rate[0]),
            home_default_strength=not home_known,
            away_default_strength=not away_known,
            fitted_teams=len(fitted),
        )
        if not all(isfinite(v) for v in values.values() if type(v) is float):
            raise ValueError("拟合参数未产生有效的进攻/防守强度")
        return values

    def _guarded_grid(self, home, away, *, force_prior=(False, False)):
        """Constrain only this prediction's rho; never mutate fitted parameters.

        The four DC multipliers require max(-1/lambda, -1/mu) <= rho <=
        min(1, 1/(lambda*mu)). Use the upstream routine's rates so bounds and
        the matrix share the same exp arithmetic. Boundary roundoff is handled
        by at most eight representable steps toward zero, explicitly recorded.
        Other invalid matrices still fail the caller's checks; no cell is clipped.
        """
        from penaltyblog.models.probabilities import compute_dixon_coles_probabilities

        params = self.engine.get_params()
        prior = getattr(self, "prior_parameters", {})
        strengths = tuple(
            float(
                params[f"{kind}_{team}"]
                if not forced and f"{kind}_{team}" in params
                else prior[kind]
            )
            for kind in ("attack", "defence")
            for team, forced in zip((home, away), force_prior, strict=True)
        )
        advantage, original = float(params["home_advantage"]), float(params["rho"])
        if not np.isfinite((*strengths, advantage, original)).all():
            raise ValueError("拟合参数未产生有效的比分概率矩阵")
        grid = np.empty(15 * 15, dtype=np.float64)
        home_rate, away_rate = np.empty(1), np.empty(1)

        def compute(rho):
            compute_dixon_coles_probabilities(
                *strengths, advantage, rho, 15, grid, home_rate, away_rate
            )

        compute(original)
        h, a = float(home_rate[0]), float(away_rate[0])
        if not all(isfinite(v) and v > 0 for v in (h, a, h * a)):
            raise ValueError("拟合参数未产生有效的比分概率矩阵")
        lower, upper = max(-1 / h, -1 / a), min(1.0, 1 / (h * a))
        rho = float(np.clip(original, lower, upper))
        reason = "outside_legal_interval" if rho != original else None
        if rho != original:
            compute(rho)
        steps = 0
        while (grid.reshape(15, 15)[:2, :2] < 0).any() and steps < 8:
            rho = float(np.nextafter(rho, 0.0))
            compute(rho)
            steps += 1
        if steps and reason is None:
            reason = "boundary_roundoff"
        return grid.reshape(15, 15)[:10, :10], {
            "rho_clipped": rho != original,
            "rho_before": original,
            "rho_after": rho,
            "rho_legal_interval": [lower, upper],
            "rho_clip_reason": reason,
            "rho_roundoff_steps": steps,
        }

    def save(self, path: Path) -> None:
        if self.engine is None:
            raise ValueError("请先训练模型")
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        staged = NamedTemporaryFile(dir=path.parent, delete=False)
        temp = Path(staged.name)
        try:
            with staged:
                pickle.dump(self, staged, protocol=pickle.HIGHEST_PROTOCOL)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)

    @classmethod
    def load(cls, path: Path) -> Self:
        """Load only artifacts produced by a trusted local training run."""
        with Path(path).open("rb") as stream:
            model = pickle.load(stream)
        if not isinstance(model, cls) or model.engine is None:
            raise ValueError("模型文件类型不正确")
        model.sources = model_sources(model)
        model.pooled = getattr(model, "pooled", False)
        return model
