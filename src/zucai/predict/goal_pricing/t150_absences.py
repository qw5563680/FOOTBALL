"""Point-in-time evidence for the owner-selected T164 absence treatment."""

import hashlib
import json
from collections import Counter

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from zucai.models import Match, Team
from zucai.predict.base import utc
from zucai.predict.goal_pricing.national_targets import route_national_target
from zucai.predict.goal_pricing.replay import _read_session
from zucai.predict.goal_pricing.t164_selection import HOLDOUT_START, trial_values
from zucai.predict.goal_pricing.version_parameters import OWNER_PERSONNEL_MODE
from zucai.stats_cursor import CURSOR_FILE, cursor_files, is_cursor_file, load_cursor
from zucai.stats_match_identity import verified_match_groups
from zucai.stats_schedule import fixture_season_region, is_error_review

EXAMPLE = "jc:2043538"
BATCH_PATH = "forecasts/2026-12-19/50069885477-1"
SIDES = ("home", "away")


def _fit(context, trial):
    coefficients = context.coefficients(trial)
    return dict(
        cutoff_utc=context.cutoff.isoformat(),
        n_sides=coefficients["players"]["n_sides"],
        training=context.fold.training_player_absence_counts(trial),
        personnel={scope: row["personnel"] for scope, row in coefficients["candidate"].items()},
    )


def read_example(archive):
    from zucai.predict.goal_pricing.health_check import _read_batch

    files = json.loads((archive / "forecast_manifest.json").read_bytes())["files"]
    for name in ("forecast.json", "absences.json"):
        path = f"{BATCH_PATH}/{name}"
        if hashlib.sha256((archive / path).read_bytes()).hexdigest() != files[path]:
            raise ValueError(f"T150 冻结批次校验不符 {path}")
    batch, frozen = _read_batch(archive / BATCH_PATH)
    if not frozen or EXAMPLE not in frozen or {"match_id": EXAMPLE} not in batch["predictions"]:
        raise ValueError("T150 缺少拜仁这场的冻结预测或赛前名单")
    return utc(batch["as_of_utc"]), frozen


def example(context, trial, frozen):
    fixture, _ = route_national_target(context.corpus.fixture(EXAMPLE), context.corpus._fixtures)
    targets = context.targets([fixture], frozen_absences=frozen)
    [actual] = context.fold.predict(trial, targets)
    [without] = context.fold.predict(trial, targets, use_absences=False)
    sides = {}
    for side in SIDES:
        listed = frozen[EXAMPLE][side]
        names = {
            int(p["player_id"]): p["player_name"]
            for p in listed["records"]
            if p["status"] == "确定缺阵"
        }
        slot = actual["t164_inputs"]["personnel"][side]
        if trial.personnel_mode == "expected":
            if slot["absence_players_n"] != listed["missing_n"]:
                raise ValueError("猜首发与拜仁例子冻结名单不符")
            sides[side] = dict(
                lineup=slot["expected_lineup"],
                attack=slot["lineup_attack_delta"],
                defense=slot["lineup_defense_delta"],
                with_absences=actual[f"expected_{side}_goals"],
                without_absences=without[f"expected_{side}_goals"],
            )
            continue
        players = slot["absence_players"]
        if (
            players is None
            or len(players) != listed["missing_n"]
            or {p["player_id"] for p in players} != names.keys()
        ):
            raise ValueError(f"T150 拜仁例子的{side}逐人明细与冻结名单不符")
        sides[side] = dict(
            players=[dict(p, name=names[p["player_id"]]) for p in players],
            attack=slot["absence_attack"],
            defense=slot["absence_defense"],
            with_absences=actual[f"expected_{side}_goals"],
            without_absences=without[f"expected_{side}_goals"],
        )
    return dict(
        **_fit(context, trial),
        match_id=EXAMPLE,
        sides=sides,
        configuration=trial_values(trial),
        matches=len(context.history),
    )


def check_strength(latest, sample):
    weights = latest["personnel"].get("league", {})
    mode = "expected" if "expected_own_attack" in weights else "weighted"
    names = (
        f"{mode}_own_attack",
        f"{mode}_other_defense",
        "own_today_attack",
        "other_today_defense",
        "own_absent_minutes",
        "other_absent_minutes",
    )
    if not any(weights.get(name, 0) > 0 for name in names):
        raise ValueError("最后月初联赛组伤停力度均为零或缺失，停止回放，交所有者决定")
    if all(side["with_absences"] == side["without_absences"] for side in sample["sides"].values()):
        raise ValueError("拜仁例子两队预期进球均未变化，停止回放，交所有者决定")


def audit_strength(replay, archive, end, parameters, trial):
    """Inspect only the fixed winner. Never score a candidate on evaluation outcomes."""
    if trial.personnel_mode != OWNER_PERSONNEL_MODE or trial.use_absence_counts:
        raise ValueError("最后一次回放的伤停读法与所有者指定的不符")
    cutoff, frozen = read_example(archive)
    if cutoff > end:
        raise ValueError("拜仁例子晚于回放截止")
    months = pd.date_range(utc(HOLDOUT_START).ceil("D"), end, freq="MS")
    monthly = [_fit(replay._new_fold(month, parameters), trial) for month in months]
    sample = example(replay._new_fold(cutoff, parameters), trial, frozen)
    check_strength(monthly[-1], sample)
    return dict(monthly=monthly, example=sample)


def player_errors(archive, database, coverage):
    """Pair the saved collection progress with identities from the same data commit."""
    progress = coverage["fixture_progress"]
    counts = progress["current"]["review_pending_by_endpoint"]
    now = utc(progress["observed_utc"])
    manifest = json.loads((archive / "feed_manifest.json").read_bytes())["files"]
    expected = {name: sha for name, sha in manifest.items() if is_cursor_file(name)}
    observed = {
        path.relative_to(archive).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in cursor_files(archive / CURSOR_FILE)
    }
    if observed != expected:
        raise ValueError("出错待核依据与数据提交的游标清单不一致")
    cursor = load_cursor(archive / CURSOR_FILE)
    games = set()
    for record in cursor["records"].values():
        unit = record["unit"]
        if unit["endpoint"] != "players" or not is_error_review(unit, cursor):
            continue
        if (
            fixture_season_region(utc(unit["kickoff_utc"]), now, unit["league_id"], unit["season"])
            == "current"
        ):
            games.add(unit["match_id"])
    engine = _read_session(database)
    try:
        with Session(engine) as session:
            groups = verified_match_groups(session, as_of=now)
            teams = {}
            for key, home, away in session.execute(
                select(Match.match_id, Match.home_team_id, Match.away_team_id).where(
                    Match.match_id.in_(games)
                )
            ):
                teams[groups.get(key, frozenset({key}))] = (home, away)
            if len(teams) != counts["players"]:
                raise ValueError("球员数据出错待核场次与同一提交的进度不一致")
            totals = Counter(team for ids in teams.values() for team in ids)
            top = sorted(totals, key=lambda team: (-totals[team], team))[:20]
            names = dict(session.execute(select(Team.id, Team.name).where(Team.id.in_(top))).all())
    finally:
        engine.dispose()
    return dict(
        counts=counts,
        teams=[dict(team_id=team, name=names[team], errors=totals[team]) for team in top],
    )
