"""Walk-forward 1X2 evaluation; prices are held outside the fitting frame."""

import logging
import re
from collections import Counter, defaultdict
from datetime import datetime
from types import MappingProxyType

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from zucai.models import ClosingOdds, Match, Odds, Result, Team
from zucai.predict.availability import FD_REPLAY_RESTORED, replay_history
from zucai.predict.base import (
    availability_sources,
    normalize_sources,
    utc,
)
from zucai.predict.derive import had, hafu
from zucai.predict.dixon_coles import (
    DisconnectedPoolTeam,
    DixonColes,
    InsufficientHistory,
    InsufficientLeagueHistory,
)
from zucai.predict.hafu_share import (
    HAFU_LABELS,
    HAFU_SELECTIONS,
    MIN_HT_MATCHES,
    ht_outcome_from_scores,
    share_from_rows,
)
from zucai.predict.placeholder_overlaps import screen_training_overlaps
from zucai.predict.pooled import (
    POOL,
    POOL_FITTING_METHOD,
    evaluation_history,
    fitting_history,
)
from zucai.predict.seasons import (
    parse_seasons,
    season_bounds,
    season_for,
    season_is_complete_eligible,
)
from zucai.predict.training_sources import apif_history_sources
from zucai.sources.sporttery import BEIJING

LOG = logging.getLogger(__name__)


def read_archive_evidence(session: Session):
    """Read static source facts for reuse with this same immutable archive only.

    Independent of the visible result view. Result rows, conflict quarantine,
    and evidence applicability must still be computed for each cutoff.
    """
    from zucai.result_source_identity import load_result_identities
    from zucai.result_source_links import load_result_links
    from zucai.source_result_quarantine import read_archive_bridge_graph
    from zucai.sources.fd_apif_counterpart import read_archive_training_claims

    return MappingProxyType(
        dict(
            links=tuple(load_result_links(session)),
            identities=MappingProxyType(load_result_identities(session)),
            bridge_graph=read_archive_bridge_graph(session),
            training_claims=read_archive_training_claims(session),
        )
    )


def read_history(
    session: Session,
    league=None,
    source=None,
    *,
    replay_known_after=None,
    training_leagues=None,
    source_selection=None,
    archive_evidence=None,
) -> pd.DataFrame:
    if source_selection not in (None, "legacy", "cutoff"):
        raise ValueError("未知赛果来源选择协议")
    sources = normalize_sources(source)
    apif_domestic = apif_history_sources()
    if (
        league in apif_domestic
        and sources is not None
        and not set(sources) <= apif_domestic[league]
    ):
        raise ValueError(f"{league} 的训练来源仅限显式配置：{sorted(apif_domestic[league])}")
    home, away, counterpart = aliased(Team), aliased(Team), aliased(Match)
    query = (
        select(
            Match.match_id,
            Match.source,
            Match.league,
            Match.counterpart_id,
            Match.kickoff_utc,
            Match.result_checked_utc,
            Result.available_utc,
            Result.available_source,
            home.name.label("home"),
            away.name.label("away"),
            home.aliases.label("home_aliases"),
            away.aliases.label("away_aliases"),
            Result.home_goals,
            Result.away_goals,
            Result.ht_home_goals,
            Result.ht_away_goals,
            Match.home_team_id.label("home_id"),
            Match.away_team_id.label("away_id"),
            counterpart.source.label("counterpart_source"),
            counterpart.league.label("counterpart_league"),
            counterpart.home_team_id.label("counterpart_home_id"),
            counterpart.away_team_id.label("counterpart_away_id"),
            counterpart.kickoff_utc.label("counterpart_kickoff_utc"),
        )
        .select_from(Match)
        .join(Result, Result.match_id == Match.match_id)
        .join(home, home.id == Match.home_team_id)
        .join(away, away.id == Match.away_team_id)
        .outerjoin(counterpart, counterpart.match_id == Match.counterpart_id)
        .where(Match.status == "finished")
    )
    if training_leagues is not None:
        query = query.where(Match.league.in_(training_leagues))
    elif league is not None:
        query = query.where(Match.league == league)
    if sources is not None:
        query = query.where(Match.source.in_(sources))
    result = session.execute(query.order_by(Match.kickoff_utc, Match.match_id))
    frame = pd.DataFrame(result.all(), columns=result.keys())
    if frame.empty:
        raise InsufficientHistory("没有已完赛的赛果。可先运行公开样例")
    if frame.league.nunique() > 1 and training_leagues is None:
        raise ValueError("存在多个联赛，请用 --league 选择单一联赛")
    if sources is None and frame.source.nunique() > 1:
        raise ValueError("存在多个来源，请用 --source 显式选择来源范围")
    frame.attrs["sources"] = sources or sorted(frame.source.unique())
    from zucai.predict.training_sources import actual_result_leagues
    from zucai.sources.fd_apif_counterpart import verified_training_links

    frame.attrs["verified_apif_fd_links"] = verified_training_links(
        session,
        frame.match_id,
        archive_claims=None if archive_evidence is None else archive_evidence["training_claims"],
    )
    legacy = source_selection == "legacy" or (
        source_selection is None
        and (
            training_leagues is not None
            or league in actual_result_leagues()
            and set(frame.attrs["sources"]) <= {"fd", "jc"}
        )
    )
    if legacy:
        # PR136 preserves the seven old-policy domestic streams. The European
        # pool retains priority/availability rules, but earlier paid arrivals can
        # expand its corpus before a later JC result replaces that representative.
        from zucai.predict.pooled import (
            legacy_linked_representatives,
            linked_representatives,
            related_result_links,
        )

        for key in ("kickoff_utc", "available_utc"):
            frame[key] = pd.to_datetime(frame[key], utc=True, format="ISO8601")
        proofs = []
        if training_leagues is not None:
            from zucai.result_source_links import load_result_links

            links = (
                load_result_links(session)
                if archive_evidence is None
                else archive_evidence["links"]
            )
            proofs = related_result_links(frame, links)
            frame = legacy_linked_representatives(frame, retain_links=bool(proofs))
            frame.attrs["training_leagues"] = sorted(training_leagues)
        if proofs:
            # Only dated relations need per-cutoff resolution. Identity times
            # inform overlap screening only, never the legacy availability clock.
            from zucai.result_source_identity import load_result_identities

            identities = (
                load_result_identities(session)
                if archive_evidence is None
                else archive_evidence["identities"]
            )
            frame["identity_verified_utc"] = pd.to_datetime(
                frame.match_id.map(identities), utc=True, format="ISO8601"
            )
            frame.attrs.update(
                linked_source_selection=True,
                legacy_source_policy=True,
                verified_result_links=proofs,
            )
            screen_training_overlaps(linked_representatives(frame))
        else:
            screen_training_overlaps(frame)
        frame["available_source"] = availability_sources(frame)
        frame.attrs["replay_delay"] = None
        return (
            replay_history(frame, replay_known_after) if replay_known_after is not None else frame
        )
    from zucai.result_source_identity import load_result_identities

    identities = (
        load_result_identities(session)
        if archive_evidence is None
        else archive_evidence["identities"]
    )
    frame["identity_verified_utc"] = frame.match_id.map(identities)
    frame["provider_identity_verified"] = [
        all(
            len(
                [
                    alias
                    for alias in aliases
                    if re.fullmatch(
                        rf"{re.escape(row.source)}:{re.escape(row.league)}:team:[1-9][0-9]*", alias
                    )
                ]
            )
            == 1
            for aliases in (row.home_aliases, row.away_aliases)
        )
        for row in frame.itertuples()
    ]
    if league in apif_domestic and not set(frame.attrs["sources"]) <= apif_domestic[league]:
        raise ValueError(f"{league} 的训练来源仅限显式配置：{sorted(apif_domestic[league])}")
    for key in ("kickoff_utc", "available_utc", "result_checked_utc", "counterpart_kickoff_utc"):
        frame[key] = pd.to_datetime(frame[key], utc=True, format="ISO8601")
    if training_leagues is not None or league == "欧国联" or league in apif_domestic:
        from zucai.predict.pooled import linked_representatives, source_eligible_history
        from zucai.predict.training_sources import actual_result_leagues

        # Keep all rows for each later fit/fold. A later counterpart must never
        # remove the result that was available at an earlier prediction cutoff.
        frame.attrs["linked_source_selection"] = True
        frame.attrs["verified_result_links"] = [
            (row.match_id, row.counterpart_id)
            for row in frame.itertuples()
            if row.source != row.counterpart_source
            and (row.league, row.home_id, row.away_id)
            == (row.counterpart_league, row.counterpart_home_id, row.counterpart_away_id)
            and abs(row.kickoff_utc - row.counterpart_kickoff_utc) <= pd.Timedelta(hours=3)
        ]
        from zucai.result_source_links import load_result_links

        links = (
            load_result_links(session) if archive_evidence is None else archive_evidence["links"]
        )
        frame.attrs["verified_result_links"].extend(links)
        from zucai.cross_day_decisions import load_decisions
        from zucai.source_result_quarantine import (
            complete_old_source_links,
            pending_fd_identity_overlaps,
        )

        frame.attrs["verified_result_links"] = complete_old_source_links(
            session,
            frame,
            frame.attrs["verified_result_links"],
            archive_bridge_graph=None
            if archive_evidence is None
            else archive_evidence["bridge_graph"],
        )
        frame.attrs["cross_day_decisions"] = load_decisions(session)

        frame.attrs["pending_fd_identity_overlaps"] = pending_fd_identity_overlaps(
            session, frame, identities, frame.attrs["verified_result_links"]
        )
        if training_leagues is not None:
            frame.attrs["training_leagues"] = sorted(training_leagues)
        checkable = source_eligible_history(frame)
        unproven_added = (
            checkable.league.isin(actual_result_leagues())
            & checkable.source.isin(("apif", "fdorg"))
            & checkable.available_utc.isna()
        )
        checked = linked_representatives(checkable.loc[~unproven_added].copy())
        frame.attrs["linked_rows_excluded"] = checked.attrs["linked_rows_excluded"]
        # T63 keeps every arrival for per-cutoff selection. A later unlinked
        # source must not veto an earlier usable result at this cutoff-free read.
        # Preserve legacy eager checks for leagues without the added-source path.
        deferred_leagues = set(
            frame.loc[
                frame.league.isin(actual_result_leagues()) & frame.source.isin(("apif", "fdorg")),
                "league",
            ]
        )
        screen_training_overlaps(checked.loc[~checked.league.isin(deferred_leagues)])
    else:
        screen_training_overlaps(frame)
    frame["available_source"] = availability_sources(frame)
    frame.attrs["replay_delay"] = None
    if replay_known_after is not None:
        return replay_history(frame, replay_known_after)
    return frame


def market_probabilities(rows, kickoffs):
    """Latest complete, coherent, strictly pre-kickoff three-way decimal quote per match."""
    snapshots = defaultdict(dict)
    for key, stamp, selection, price in rows:
        if key in kickoffs and selection in ("h", "d", "a"):
            time = utc(stamp)
            if time < kickoffs[key]:
                snapshots[key, time][selection] = price
    latest = {}
    for (key, _time), snapshot in sorted(snapshots.items()):
        if set(snapshot) != {"h", "d", "a"}:
            continue
        prices = np.array([snapshot[k] for k in "hda"], dtype=float)
        if np.isfinite(prices).all() and (prices > 1).all():
            inverse = 1 / prices
            latest[key] = tuple(inverse / inverse.sum())
    return latest


def read_market(session: Session, games: pd.DataFrame, *, jc_only=False):
    query = (
        select(Odds.match_id, Odds.snapshot_utc, Odds.selection, Odds.price)
        .join(Match, Match.match_id == Odds.match_id)
        .where(
            Match.match_id.in_(games.match_id.tolist()),
            Odds.pool == "had",
            Odds.line == 0,
            Odds.snapshot_utc < Match.kickoff_utc,
        )
    )
    if jc_only:
        query = query.where(Match.source == "jc")
    return market_probabilities(
        session.execute(query), dict(zip(games.match_id, games.kickoff_utc, strict=True))
    )


def closing_probabilities(rows):
    """Publisher closing prices: comparison only, never executable or model inputs."""
    choices = {}
    preference = {"B365": 0, "PS": 1, "Avg": 2}
    for key, book, home, draw, away in rows:
        if book not in preference:
            continue
        values = np.asarray([home, draw, away], dtype=float)
        if not np.isfinite(values).all() or not (values > 1).all():
            continue
        if key not in choices or preference[book] < choices[key][0]:
            inverse = 1 / values
            choices[key] = preference[book], tuple(inverse / inverse.sum())
    return {key: value[1] for key, value in choices.items()}


def read_closing(session: Session, games: pd.DataFrame):
    return closing_probabilities(
        session.execute(
            select(
                ClosingOdds.match_id,
                ClosingOdds.bookmaker,
                ClosingOdds.h,
                ClosingOdds.d,
                ClosingOdds.a,
            ).where(
                ClosingOdds.match_id.in_(games.match_id.tolist()),
                ClosingOdds.pool == "had",
                ClosingOdds.basis == "publisher_closing",
            )
        )
    )


def hafu_market_probabilities(rows, kickoffs):
    """Latest complete, coherent, strictly pre-kickoff nine-way hafu quote per match.

    Comparison benchmark only: these probabilities never enter any estimate,
    model, calibration or selection.
    """
    snapshots = defaultdict(dict)
    for key, stamp, selection, price in rows:
        if key in kickoffs and selection in HAFU_SELECTIONS:
            time = utc(stamp)
            if time < kickoffs[key]:
                snapshots[key, time][selection] = price
    latest = {}
    for (key, _time), snapshot in sorted(snapshots.items()):
        if set(snapshot) != set(HAFU_SELECTIONS):
            continue
        prices = np.array([snapshot[k] for k in HAFU_SELECTIONS], dtype=float)
        if np.isfinite(prices).all() and (prices > 1).all():
            inverse = 1 / prices
            latest[key] = tuple(inverse / inverse.sum())
    return latest


def read_hafu_market(session: Session, games: pd.DataFrame):
    query = (
        select(Odds.match_id, Odds.snapshot_utc, Odds.selection, Odds.price)
        .join(Match, Match.match_id == Odds.match_id)
        .where(
            Match.match_id.in_(games.match_id.tolist()),
            Odds.pool == "hafu",
            Odds.line == 0,
            Odds.snapshot_utc < Match.kickoff_utc,
        )
    )
    return hafu_market_probabilities(
        session.execute(query), dict(zip(games.match_id, games.kickoff_utc, strict=True))
    )


def _metrics(observations):
    if not observations:
        return {
            "n": 0,
            "log_loss": None,
            "brier": None,
            "calibration": [],
            "draw_mean": None,
            "draw_rate": None,
            "draw_bias": None,
        }
    actual, forecasts = zip(*observations, strict=True)
    probs = np.asarray(forecasts)
    target = np.eye(3)[list(actual)]
    bins = np.minimum((probs * 10).astype(int), 9)
    calibration = []
    for i in range(10):
        mask = bins == i
        if mask.any():
            calibration.append(
                {
                    "lower": i / 10,
                    "n": int(mask.sum()),
                    "mean_p": float(probs[mask].mean()),
                    "observed": float(target[mask].mean()),
                }
            )
    assigned = probs[np.arange(len(actual)), list(actual)]
    return {
        "n": len(actual),
        "log_loss": float(-np.log(np.maximum(assigned, 1e-15)).mean()),
        "brier": float(np.square(probs - target).sum(axis=1).mean()),
        "calibration": calibration,
        "draw_mean": float(probs[:, 1].mean()),
        "draw_rate": float(target[:, 1].mean()),
        "draw_bias": float(probs[:, 1].mean() - target[:, 1].mean()),
    }


def _hafu_metrics(observations):
    if not observations:
        return {"n": 0, "log_loss": None, "brier": None, "calibration": [], "outcomes": []}
    actual, forecasts = zip(*observations, strict=True)
    probs = np.asarray(forecasts)
    target = np.eye(9)[list(actual)]
    bins = np.minimum((probs * 10).astype(int), 9)
    calibration = []
    for i in range(10):
        mask = bins == i
        if mask.any():
            calibration.append(
                {
                    "lower": i / 10,
                    "n": int(mask.sum()),
                    "mean_p": float(probs[mask].mean()),
                    "observed": float(target[mask].mean()),
                }
            )
    assigned = probs[np.arange(len(actual)), list(actual)]
    outcomes = [
        {
            "outcome": HAFU_SELECTIONS[i],
            "label": HAFU_LABELS[HAFU_SELECTIONS[i]],
            "n": len(actual),
            "mean_p": float(probs[:, i].mean()),
            "actual": int(target[:, i].sum()),
            "observed": float(target[:, i].mean()),
        }
        for i in range(9)
    ]
    return {
        "n": len(actual),
        "log_loss": float(-np.log(np.maximum(assigned, 1e-15)).mean()),
        "brier": float(np.square(probs - target).sum(axis=1).mean()),
        "calibration": calibration,
        "outcomes": outcomes,
    }


def _summary(records):
    observations = [(r["actual"], r["probabilities"]) for r in records]
    result = {
        "model": _metrics(observations),
        "uniform": _metrics([(r["actual"], (1 / 3,) * 3) for r in records]),
        "without_prior": _metrics(
            [(r["actual"], r["probabilities"]) for r in records if not r["unknown_team_prior"]]
        ),
        "unknown_team": _metrics(
            [(r["actual"], r["probabilities"]) for r in records if r["unknown_team_prior"]]
        ),
        "jc_linked": _metrics(
            [(r["actual"], r["probabilities"]) for r in records if r["jc_linked"]]
        ),
    }
    result["unknown_team_share"] = result["unknown_team"]["n"] / len(records) if records else 0.0
    for field, paired in (("market", "paired_model"), ("closing", "closing_paired_model")):
        rows = [r for r in records if r[field] is not None]
        result[field] = _metrics([(r["actual"], r[field]) for r in rows])
        result[paired] = _metrics([(r["actual"], r["probabilities"]) for r in rows])
    if records and "league" in records[0]:
        for name in ("model", "uniform", "market", "paired_model"):
            rows = [r for r in records if name in ("model", "uniform") or r["market"] is not None]
            probabilities = [
                1 / 3
                if name == "uniform"
                else (r["market"] if name == "market" else r["probabilities"])[0]
                for r in rows
            ]
            result[name]["home_mean"] = float(np.mean(probabilities)) if rows else None
            result[name]["home_rate"] = (
                float(np.mean([r["actual"] == 0 for r in rows])) if rows else None
            )
            result[name]["home_bias"] = (
                result[name]["home_mean"] - result[name]["home_rate"] if rows else None
            )
    return result


def evaluate(
    history,
    market,
    *,
    since: datetime | None = None,
    as_of: datetime,
    half_life_days=90,
    strict_availability=False,
    seasons=None,
    fold="weekly",
    closing=None,
    unknown_team_prior=True,
    parameters_by_season=None,
    draw_calibration=False,
    calibration_by_season=None,
    target_leagues=None,
    hafu_market=None,
    target_match_ids=None,
):
    if fold not in ("weekly", "monthly"):
        raise ValueError("fold 须为weekly或monthly")
    pooled = target_leagues is not None
    if history.empty or (not pooled and history.league.nunique() != 1):
        raise ValueError("评估须指定有历史的单一联赛")
    league = history.attrs.get("pool_name", POOL) if pooled else history.league.iloc[0]
    selected = parse_seasons(seasons, league)
    start = (
        utc(since)
        if since is not None
        else (
            season_bounds(selected[0], league)[0]
            if selected
            else history.kickoff_utc.min().normalize()
        )
    )
    end = utc(as_of)
    if start >= end:
        raise ValueError("回测开始时间须早于截止时间")
    if strict_availability:
        if (
            history.attrs.get("replay_delay") is not None
            or (availability_sources(history) == "replayed").any()
        ):
            raise ValueError("--strict-availability 与 --replay-known-after 互斥")
        history = history.loc[availability_sources(history) != "assumed"].copy()
        history.attrs["strict_availability"] = True
    # Use labels available by the evaluation end. The full history remains the fit input.
    labels = evaluation_history(history, end)
    period = labels.loc[(labels.kickoff_utc >= start) & (labels.kickoff_utc < end)].copy()
    if pooled:
        period = period.loc[period.league.isin(target_leagues)]
    period["season"] = [season_for(k, league) for k in period.kickoff_utc]
    if selected:
        period = period.loc[period.season.isin(selected)]
    if target_match_ids is not None:
        # Evaluation shards share the full training history and the same label horizon.
        period = period.loc[period.match_id.isin(target_match_ids)]
    evaluation = period.loc[
        (period.available_utc < end) & (period.available_utc > period.kickoff_utc)
    ].copy()
    if fold == "weekly":
        boundaries = evaluation.kickoff_utc.dt.normalize() - pd.to_timedelta(
            evaluation.kickoff_utc.dt.day_of_week, unit="D"
        )
    else:
        boundaries = evaluation.kickoff_utc.map(lambda k: k.normalize().replace(day=1))
    # A week crossing the season boundary must not use the new season's chosen
    # parameter before that choice existed. Split it at the season boundary.
    evaluation["fold_start"] = [
        max(boundary, season_bounds(season, league)[0])
        for boundary, season in zip(boundaries, evaluation.season, strict=True)
    ]
    records, folds = [], []
    half_records = []
    half_excluded = Counter()
    league_half_excluded = defaultdict(Counter)
    league_half_scored = Counter()
    league_evaluated = Counter()
    skipped = Counter()
    season_skipped = defaultdict(Counter)
    training_count = assumed_training_count = replayed_training_count = 0
    evaluated_count = assumed_eval_count = replayed_eval_count = 0
    restored_fd_kickoffs = {}
    closing = closing or {}
    for (season, boundary), fixtures in evaluation.groupby(["season", "fold_start"], sort=True):
        days = (parameters_by_season or {}).get(season, half_life_days)
        calibrate = (calibration_by_season or {}).get(season, draw_calibration)
        cutoff = boundary - pd.Timedelta(microseconds=1)
        info = dict(
            season=season,
            cutoff_utc=cutoff.isoformat(),
            half_life_days=days,
            draw_calibration=calibrate,
            eligible=len(fixtures),
            skipped={},
        )
        folds.append(info)
        try:
            model = DixonColes(
                days,
                unknown_team_prior=unknown_team_prior,
                draw_calibration=calibrate,
                **({"pooled": True} if pooled else {}),
            ).fit(history, as_of=cutoff)
        except (InsufficientHistory, ValueError) as exc:
            reason = "warmup" if isinstance(exc, InsufficientHistory) else "fit_failed"
            skipped[reason] += len(fixtures)
            season_skipped[season][reason] += len(fixtures)
            info.update(status=reason, skipped={reason: len(fixtures)}, **_summary([]))
            LOG.warning("截点 %s %s：%s", cutoff, reason, exc)
            continue
        info.update(
            status="fitted",
            training_games=model.training_rows,
            last_available_utc=model.latest_available.isoformat(),
            assumed_training_share=model.assumed_training_share,
            replayed_training_share=model.replayed_training_share,
            draw_offset=model.draw_offset,
            calibration_training_rows=model.calibration_training_rows,
            calibration_skipped_training_rows=model.calibration_skipped_training_rows,
        )
        if pooled:
            info.update(
                training_leagues=model.training_leagues,
                home_advantage=model.engine.get_params()["home_advantage"],
                fitting_method=model.fitting_method,
                solver_diagnostics=model.solver_diagnostics,
            )
            LOG.info(
                "%s %s %s：训练 %d 场，评估 %d 场，半衰期 %s",
                league,
                season,
                boundary,
                model.training_rows,
                len(fixtures),
                days,
            )
        if hasattr(model, "cup_training_selection"):
            info.update(
                cup_training_selection=model.cup_training_selection,
                league_rows_before_component=model.league_rows_before_component,
            )
        training_count += model.training_rows
        assumed_training_count += model.assumed_training_rows
        replayed_training_count += model.replayed_training_rows
        # The share comes from exactly the rows this fold's fit consumed.
        fit_rows, _ = fitting_history(history, cutoff, pooled=pooled)
        if FD_REPLAY_RESTORED in fit_rows:
            restored = fit_rows.loc[fit_rows[FD_REPLAY_RESTORED].eq(True)]
            restored_fd_kickoffs.update(zip(restored.match_id, restored.kickoff_utc, strict=True))
        fold_half = share_from_rows(fit_rows.to_dict("records"))
        fold_half = (
            dict(tier="pool" if pooled else "league", **fold_half)
            if fold_half is not None and fold_half["ht_matches"] >= MIN_HT_MATCHES
            else None
        )
        info["half_share"] = fold_half
        fold_records = []
        for row in fixtures.to_dict("records"):
            try:
                matrix, meta = model.predict_with_metadata(row)
                probs = had(matrix)
            except ValueError as exc:
                if isinstance(exc, InsufficientLeagueHistory):
                    reason = "insufficient_league_history"
                elif isinstance(exc, DisconnectedPoolTeam):
                    reason = "disconnected_pool_team"
                elif isinstance(exc, InsufficientHistory):
                    reason = "unknown_team"
                else:
                    reason = "invalid_grid"
                skipped[reason] += 1
                season_skipped[season][reason] += 1
                info["skipped"][reason] = info["skipped"].get(reason, 0) + 1
                continue
            score = row["home_goals"] - row["away_goals"]
            counterpart = row.get("counterpart_id")
            counterpart = counterpart if isinstance(counterpart, str) else ""
            record = dict(
                match_id=row["match_id"],
                season=season,
                actual=0 if score > 0 else 1 if score == 0 else 2,
                probabilities=tuple(probs[k] for k in "hda"),
                unknown_team_prior=meta["unknown_team_prior"],
                jc_linked=(row["source"] == "jc" and bool(counterpart))
                or counterpart.startswith("jc:"),
                available_source=row.get("available_source") or "captured",
                closing=closing.get(row["match_id"]),
                market=market.get(row["match_id"]),
            )
            if pooled:
                record["league"] = row["league"]
            fold_records.append(record)
            if row.get(FD_REPLAY_RESTORED) is True:
                restored_fd_kickoffs[row["match_id"]] = row["kickoff_utc"]
            ht_actual = ht_outcome_from_scores(row.get("ht_home_goals"), row.get("ht_away_goals"))
            scored_league = row["league"] if pooled else league
            if pooled:
                league_evaluated[scored_league] += 1
            if ht_actual is None:
                half_excluded["no_half_score"] += 1
                if pooled:
                    league_half_excluded[scored_league]["no_half_score"] += 1
            elif fold_half is None:
                half_excluded["fold_share_insufficient"] += 1
                if pooled:
                    league_half_excluded[scored_league]["fold_share_insufficient"] += 1
            else:
                derived = hafu(matrix, fold_half["share"])
                fixed = hafu(matrix, 0.5)
                half_records.append(
                    dict(
                        match_id=row["match_id"],
                        season=season,
                        league=scored_league,
                        actual=HAFU_SELECTIONS.index(ht_actual + "hda"[record["actual"]]),
                        probabilities=tuple(derived[k] for k in HAFU_SELECTIONS),
                        fixed=tuple(fixed[k] for k in HAFU_SELECTIONS),
                        market=hafu_market.get(row["match_id"]) if hafu_market else None,
                        share=fold_half["share"],
                        tier=fold_half["tier"],
                    )
                )
                league_half_scored[scored_league] += 1
        records.extend(fold_records)
        n = len(fold_records)
        assumed = sum(r["available_source"] == "assumed" for r in fold_records)
        replayed = sum(r["available_source"] == "replayed" for r in fold_records)
        mixed = model.availability_basis != "strict" or any(
            r["available_source"] not in ("published", "captured") for r in fold_records
        )
        info.update(_summary(fold_records))
        info.update(
            assumed_eval_share=assumed / n if n else 0.0,
            replayed_eval_share=replayed / n if n else 0.0,
            availability_basis="replayed"
            if model.replayed_training_rows or replayed
            else "mixed"
            if mixed
            else "strict",
        )
        evaluated_count += n
        assumed_eval_count += assumed
        replayed_eval_count += replayed
    by_season = {}
    for season in selected or sorted(period.season.unique()):
        subset = [r for r in records if r["season"] == season]
        low, high = season_bounds(season, league)
        by_season[season] = dict(
            **_summary(subset),
            complete=start <= low and high <= end and season_is_complete_eligible(season, league),
            skipped=dict(season_skipped[season]),
            in_period=int((period.season == season).sum()),
            unavailable_labels=int(
                (period.season == season).sum() - (evaluation.season == season).sum()
            ),
        )

    def _half_block(rows):
        model_rows = rows
        market_rows = [r for r in rows if r["market"] is not None]
        return {
            "model": _hafu_metrics([(r["actual"], r["probabilities"]) for r in model_rows]),
            "fixed_half_share": _hafu_metrics([(r["actual"], r["fixed"]) for r in model_rows]),
            "market_benchmark": _hafu_metrics([(r["actual"], r["market"]) for r in market_rows]),
            "market_paired_model": _hafu_metrics(
                [(r["actual"], r["probabilities"]) for r in market_rows]
            ),
        }

    result = dict(
        **_summary(records),
        half_full_time={
            **_half_block(half_records),
            "excluded": dict(half_excluded),
            "note": (
                "半全场九分类计分：Log Loss 为主、Brier 为辅；固定占比 1/2 与开赛前最后一次"
                "竞彩半全场赔率去水隐含概率仅作对照基准，不进入任何估计或模型。"
                "回测折内带半场比分的训练行不足 300 场时整折不计分（fold_share_insufficient）；"
                "线上每日预测在同类情况下会回退到当次运行全部模型的训练行，"
                "因此低覆盖联赛的线上回退路径在回测里没有被评估。"
            ),
        },
        availability_basis="replayed"
        if replayed_training_count or replayed_eval_count
        else "mixed"
        if any(f.get("availability_basis") == "mixed" for f in folds)
        else "strict",
        assumed_training_share=assumed_training_count / training_count if training_count else 0.0,
        assumed_eval_share=assumed_eval_count / evaluated_count if evaluated_count else 0.0,
        replayed_training_share=replayed_training_count / training_count if training_count else 0.0,
        replayed_eval_share=replayed_eval_count / evaluated_count if evaluated_count else 0.0,
        replay_delay=history.attrs.get("replay_delay"),
        since_utc=start.isoformat(),
        as_of_utc=end.isoformat(),
        fold=fold,
        in_period=len(period),
        unavailable_labels=len(period) - len(evaluation),
        skipped=dict(skipped),
        folds=folds,
        seasons=by_season,
        predictions=records,
        closing_note="收盘价是赛前最后报价，由出版方赛后发布，仅作参照上限",
    )
    if restored_fd_kickoffs:
        months = Counter(
            kickoff.tz_convert(BEIJING).strftime("%Y-%m")
            for kickoff in restored_fd_kickoffs.values()
        )
        count = len(restored_fd_kickoffs)
        result["restored_fd_result_availability"] = dict(
            count=count,
            by_beijing_month=dict(sorted(months.items())),
            note=f"还原了 {count} 场赛果的可知时间，按北京时间开球月份统计。"
            "无 FD 同场关联的竞彩补采赛果继续按原采集时间计算。",
        )
    if pooled:
        result.update(
            pooled=True,
            fitting_method=POOL_FITTING_METHOD
            if any(item["status"] == "fitted" for item in folds)
            and all(
                item.get("fitting_method") == POOL_FITTING_METHOD
                for item in folds
                if item["status"] == "fitted"
            )
            else "mixed_or_no_fit",
            target_leagues=sorted(target_leagues),
            training_leagues=history.attrs.get("training_leagues", sorted(history.league.unique())),
            market_note="jc 赛前最后完整 had 快照去水，仅作对照；无快照为 null",
            by_league={
                name: {
                    season: _summary(
                        [r for r in records if r["league"] == name and r["season"] == season]
                    )
                    for season in by_season
                }
                for name in target_leagues
            },
            half_by_league={
                name: {
                    **_half_block([r for r in half_records if r["league"] == name]),
                    "excluded": dict(league_half_excluded[name]),
                    "scored": int(league_half_scored[name]),
                    "evaluated": int(league_evaluated[name]),
                    "note": (
                        "半场数据不足，暂不评估"
                        if league_half_scored[name] == 0 and league_evaluated[name]
                        else None
                    ),
                }
                for name in target_leagues
            },
        )
        if "pool_name" in history.attrs:
            result["pool_name"] = league
    return result
