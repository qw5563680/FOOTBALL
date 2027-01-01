"""Define paired, single-feature comparisons on the frozen selection window."""

from dataclasses import dataclass, replace

from zucai.predict.base import utc
from zucai.predict.goal_pricing.absence_history import BACKFILL_SOURCES
from zucai.predict.goal_pricing.learned_competitions import extra_competitions
from zucai.predict.goal_pricing.model import (
    Parameters,
    _known_coach_changes,
)
from zucai.predict.goal_pricing.same_level_form import between_national_sides
from zucai.predict.goal_pricing.t164_model import Trial
from zucai.predict.goal_pricing.t164_selection import FULL_BASE_COORDINATES
from zucai.predict.seasons import season_bounds, season_for

SIDES = ("home", "away")
_MISSING_EVIDENCE = {
    "absence_count": "缺截点前已核对的赛前伤停名单",
    "weighted_absence": "缺截点前的缺阵球员身份或实力与出场份额",
    "lineup_strength": "缺截点前可用的首发或可比较的球员实力",
    "player_strength": "缺在训练截点前可用的球员数据或目标人员名单",
    "next_match": "缺截点前能核实的下一场赛程",
    "standings": "缺当时的积分形势或已登记的赛制分区",
    "cup_status": "缺当时可核实的欧战或杯赛进度",
    "opponent_adjusted": "缺可以用于修正的同级别近况",
    "outer_width": "这一场没有走近况修正那一层",
    "draws": "这一场没有走近况修正那一层",
    "neutral_venue": "缺这批比赛适用的已批准中立场条目",
    "strict_training_absence": "缺可知时间早于训练截点的补录伤停名单",
    "strict_training_weighted_absence": "缺可知时间早于训练截点的补录伤停名单",
    "coach_discount": "缺能确认换帅并定位折扣范围的教练历史",
    "season_discount": "缺截点前可用的旧赛季赛果",
    "level_sd": "缺截点前可用的历史赛果",
    "home_sd": "缺截点前可用的历史赛果",
    "open_sd": "缺截点前可用的历史赛果",
    "national_sd": "不是国家队的比赛，或缺截点前可用的历史赛果",
    "extra_nations": "两队都没在新补的国家队赛事里踢过",
    "extra_clubs": "两队都没在新补的俱乐部国际赛事里踢过",
    "half_life": "缺截点前可用的历史赛果",
    "roster": "缺至少三场看得清的首发，没法猜",
    "on_pitch": "缺至少三场看得清的首发，没法和近来比",
    "shape": "缺至少五场十一个人位置都全的首发",
    "video": "缺至少五场事件记录，或这个赛事没有录像裁判的记录",
    "absent_minutes": "缺截点前已核对的赛前伤停名单，或最近十场里有上场时间的不到五场",
    "transfers": "转会名单里没有这两队，或最近十场里看得清首发的不到三场",
    "referee": "截点前、开球前的赛程页上没写裁判，或这个人以前没有数得出黄牌的比赛",
}
_EXTRA_LABELS = {
    "roster": "替补席和红牌停赛（只用来猜首发）",
    "on_pitch": "在场时进几个丢几个",
    "shape": "阵型变化",
    "video": "被录像裁判取消的进球",
    "absent_minutes": "缺的人平时踢多少分钟",
    "transfers": "谁转走了、谁转来了",
    "referee": "裁判平时黄牌多不多",
}


@dataclass(frozen=True)
class Arm:
    parameters: Parameters
    trial: Trial
    disabled: tuple[str, ...] = ()
    captured_training_only: bool = False
    use_neutral_venues: bool = True

    def fit_key(self):
        return self.parameters, self.disabled, self.captured_training_only, self.use_neutral_venues


@dataclass(frozen=True)
class Comparison:
    label: str
    use: Arm
    without: Arm
    enabled: bool


def _last_round_scores(base_trials, coordinate):
    scores = {}
    for row in base_trials:
        if row["coordinate"] == coordinate:
            scores[row["parameters"][coordinate]] = row["log_loss"]
    return scores


def comparison_plan(parameters, trial, base_trials, *, neutral_empty):
    chosen = Arm(parameters, trial)
    result = {}
    for key, label, mode, enabled in (
        ("absence_count", "伤停人数", "count", trial.personnel_mode == "count"),
        ("weighted_absence", "按人算缺阵", "weighted", trial.personnel_mode != "count"),
        ("lineup_strength", "首发实力差", "lineup", trial.personnel_mode == "lineup"),
        ("player_strength", "球员实力", "weighted", trial.personnel_mode != "count"),
    ):
        if trial.personnel_mode == "expected" and key == "weighted_absence":
            label = "猜首发"
        if not trial.use_absence_counts and key in {"absence_count", "lineup_strength"}:
            continue
        if key in {"weighted_absence", "player_strength"} and enabled:
            mode = trial.personnel_mode
        use = replace(chosen, trial=replace(trial, personnel_mode=mode))
        result[key] = Comparison(label, use, replace(use, disabled=(key,)), enabled)
    for key, label, level in (
        ("next_match", "动力／下一场", 1),
        ("standings", "动力／积分榜形势", 2),
        ("cup_status", "动力／欧战与杯赛状态", 3),
    ):
        use = replace(chosen, trial=replace(trial, motivation=max(trial.motivation, level)))
        result[key] = Comparison(
            label, use, replace(use, disabled=(key,)), trial.motivation >= level
        )
    result["opponent_adjusted"] = Comparison(
        "对手强弱修正",
        replace(chosen, trial=replace(trial, opponent_adjusted=True)),
        replace(chosen, trial=replace(trial, opponent_adjusted=False)),
        trial.opponent_adjusted,
    )
    result["outer_width"] = Comparison(
        "近况修正之后不再把差距拉开",
        replace(chosen, trial=replace(trial, widen=False)),
        replace(chosen, trial=replace(trial, widen=True)),
        not trial.widen,
    )
    result["draws"] = Comparison(
        "平局和比分松紧另外学的数",
        replace(chosen, trial=replace(trial, draws=True)),
        replace(chosen, trial=replace(trial, draws=False)),
        trial.draws,
    )
    neutral_control = chosen if neutral_empty else replace(chosen, use_neutral_venues=False)
    result["neutral_venue"] = Comparison("中立场", chosen, neutral_control, not neutral_empty)
    count_only = trial.personnel_mode == "count"
    label = "人数" if count_only else "人数和按人算缺阵"
    if not trial.use_absence_counts:
        label = "猜首发" if trial.personnel_mode == "expected" else "按人算缺阵"
    result["strict_training_absence"] = Comparison(
        f"训练伤停使用赛后补采名单（{label}）",
        chosen,
        replace(chosen, captured_training_only=True),
        True,
    )
    if count_only:
        weighted = replace(chosen, trial=replace(trial, personnel_mode="weighted"))
        result["strict_training_weighted_absence"] = Comparison(
            "训练伤停使用赛后补采名单（人数和按人算缺阵）",
            weighted,
            replace(weighted, captured_training_only=True),
            False,
        )
    for key, label, off in (
        ("coach_discount", "换帅折扣", 1.0),
        ("season_discount", "换季折扣", 1.0),
        ("level_sd", "联赛水平分层", 0.0),
        ("home_sd", "各赛事主场往平均收", 0.0),
        ("open_sd", "各队开放程度往平均收", 0.0),
        ("national_sd", "国家队之间的差距另外放宽", 0.0),
    ):
        scores = {n: loss for n, loss in _last_round_scores(base_trials, key).items() if n != off}
        active = getattr(parameters, key)
        tested = active if active != off else min(scores, key=scores.__getitem__)
        result[key] = Comparison(
            f"{label}（{tested:g}／关闭）",
            replace(chosen, parameters=replace(parameters, **{key: tested})),
            replace(chosen, parameters=replace(parameters, **{key: off})),
            active != off,
        )
    for key, label in (
        ("extra_nations", "新补的国家队赛事"),
        ("extra_clubs", "新补的俱乐部国际赛事"),
    ):
        use, without = (
            replace(chosen, parameters=replace(parameters, **{key: read})) for read in (True, False)
        )
        result[key] = Comparison(label, use, without, getattr(parameters, key))
    if trial.personnel_mode == "expected":
        for item, label in _EXTRA_LABELS.items():
            pair = [
                replace(trial, extras=tuple(e for e in _EXTRA_LABELS if e in kept))
                for kept in ({*trial.extras, item}, {*trial.extras} - {item})
            ]
            use, without = (replace(chosen, trial=each) for each in pair)
            result[item] = Comparison(label, use, without, item in trial.extras)
    scores = _last_round_scores(base_trials, "half_life_days")
    for days in FULL_BASE_COORDINATES[0][1]:
        reference = min((n for n in scores if n != days), key=scores.__getitem__)
        result[f"half_life_{days}"] = Comparison(
            f"半衰期 {days} 天（对照 {reference:g} 天）",
            replace(chosen, parameters=replace(parameters, half_life_days=days)),
            replace(chosen, parameters=replace(parameters, half_life_days=reference)),
            parameters.half_life_days == days,
        )
    return result


def _training_coverage(history, cutoff):
    leagues = {row["league"] for row in history}
    start = {league: season_bounds(season_for(cutoff, league), league)[0] for league in leagues}
    changes = _known_coach_changes(sorted(history, key=lambda row: row["kickoff_utc"]), cutoff)
    clubs, previous_season, backfilled_absences, changed_teams = set(), set(), set(), set()
    for row in history:
        kickoff = utc(row["kickoff_utc"])
        for side in SIDES:
            team = row[f"{side}_id"]
            clubs.add(team)
            if kickoff < start[row["league"]]:
                previous_season.add(team)
            if team in changes and kickoff < changes[team][0]:
                changed_teams.add(team)
            absence = row.get(f"{side}_absence") or {}
            if absence.get("source") in BACKFILL_SOURCES and absence.get("missing_n") is not None:
                backfilled_absences.add(team)
    return clubs, previous_season, backfilled_absences, changed_teams


def _seen_in_extras(history):
    """Teams with a match in the competitions T279 added, under the switch that reads them."""
    return {
        switch: {row[f"{side}_id"] for row in history if row["league"] in leagues for side in SIDES}
        for switch, leagues in extra_competitions().items()
    }


def _availability(target, inputs, training, neutral_venues):
    teams = {target[f"{side}_id"] for side in SIDES}
    clubs, previous_season, backfilled_absences, changed_teams = training
    personnel = inputs["personnel"]
    motivation = inputs["motivation"]
    weighted = any((slot or {}).get("absence_attack") is not None for slot in personnel.values())
    lineup = any((slot or {}).get("lineup_attack_delta") is not None for slot in personnel.values())
    backfilled_training = bool(teams & backfilled_absences)
    extras = [(slot or {}).get("extras") or {} for slot in personnel.values()]
    return {
        "roster": any(
            ((slot or {}).get("expected_lineup") or {}).get("source") == "predicted"
            for slot in personnel.values()
        ),
        "on_pitch": any(
            values.get(name) is not None
            for values in extras
            for name in ("recent_attack", "today_attack")
        ),
        "shape": any(values.get("defenders") is not None for values in extras),
        "video": any(values.get("cancelled_for") is not None for values in extras),
        "absent_minutes": any(values.get("absent_minutes") is not None for values in extras),
        "transfers": any(values.get("left_minutes") is not None for values in extras),
        "referee": bool((inputs.get("referee") or {}).get("matches")),
        "absence_count": any(slot["known"] for slot in inputs["absence"].values()),
        "weighted_absence": weighted
        or any(
            slot.get("expected_lineup") and slot.get("lineup_attack_delta") is not None
            for slot in personnel.values()
        ),
        "lineup_strength": lineup,
        "player_strength": weighted or lineup,
        "next_match": any(slot.get("next_match") is not None for slot in motivation.values()),
        "standings": any(
            value is not None
            for slot in motivation.values()
            for value in (slot.get("standings") or {}).values()
        ),
        "cup_status": any(
            value is not None
            for slot in motivation.values()
            for value in (slot.get("cup_status") or {}).values()
        ),
        "opponent_adjusted": any(
            window.get("attack_ratio") is not None or window.get("earned_attack_ratio") is not None
            for side in SIDES
            for window in inputs["form"][side]["windows"].values()
        ),
        # Both arms share one fit. Matches without a fitted correction come out identical.
        "outer_width": True,
        "draws": True,
        "neutral_venue": neutral_venues.classify(target) is not None,
        "strict_training_absence": backfilled_training,
        "strict_training_weighted_absence": backfilled_training,
        "coach_discount": bool(teams & changed_teams),
        "season_discount": bool(teams & previous_season),
        "level_sd": bool(teams & clubs),
        "home_sd": bool(teams & clubs),
        "open_sd": bool(teams & clubs),
        "national_sd": bool(teams & clubs) and between_national_sides(target["league"]),
        "half_life": bool(teams & clubs),
    }


def measure_arms(prepare, batch, arms, neutral_venues, *, training_absence_counts=None):
    groups = {}
    for arm in arms:
        groups.setdefault(arm.fit_key(), []).append(arm)
    for group in groups.values():
        context = prepare(group[0])
        targets = context.targets(batch)
        training = _training_coverage(context.history, context.cutoff)
        seen = _seen_in_extras(context.history)
        for arm in group:
            predictions = context.fold.predict(arm.trial, targets)
            if training_absence_counts is not None and arm in training_absence_counts:
                training_absence_counts[arm] = context.fold.training_player_absence_counts(
                    arm.trial
                )
            evidence = []
            for target, prediction in zip(targets, predictions, strict=True):
                inputs = prediction["t164_inputs"]
                sides = {target[f"{side}_id"] for side in SIDES}
                covered = _availability(target, inputs, training, neutral_venues)
                covered |= {switch: not sides.isdisjoint(teams) for switch, teams in seen.items()}
                evidence.append((prediction["probabilities"], covered, inputs["personnel"]))
            yield arm, evidence


def paired_rows(batch, plan, measure, selected):
    arms = dict.fromkeys(arm for pair in plan.values() for arm in (pair.use, pair.without))
    predictions = dict(measure(arms))
    selected_evidence = predictions[selected]
    output = []
    for i, fixture in enumerate(batch):
        comparisons = {}
        for key, pair in plan.items():
            prediction, coverage, _ = predictions[pair.use][i]
            field = "half_life" if key.startswith("half_life_") else key
            comparisons[key] = dict(
                label=pair.label,
                covered=coverage[field],
                enabled=pair.enabled,
                use=prediction,
                without=predictions[pair.without][i][0],
                missing=_MISSING_EVIDENCE[field] if not coverage[field] else None,
            )
        imputation = {}
        for label in (
            "absence_players_n",
            "absence_imputed_players_n",
            "absence_unseen_players_n",
            "lineup_players_n",
            "lineup_imputed_players_n",
        ):
            imputation[label] = sum(
                (person or {}).get(label) or 0 for person in selected_evidence[i][2].values()
            )
        output.append(
            dict(
                match_id=fixture["match_id"],
                kickoff_utc=utc(fixture["kickoff_utc"]).isoformat(),
                actual={
                    field: fixture.get(field)
                    for field in ("home_goals", "away_goals", "ht_home_goals", "ht_away_goals")
                },
                comparisons=comparisons,
                imputation=imputation,
            )
        )
    return output
