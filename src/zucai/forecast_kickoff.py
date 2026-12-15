"""Withdraw started games from an unpublished daily forecast without refitting."""

from datetime import UTC, datetime
from itertools import pairwise
from typing import NamedTuple

from zucai.formal_model import DIXON_COLES, GOAL_PRICING
from zucai.market_blend import MODEL_NAME as BLEND_MODEL_NAME
from zucai.market_blend import freeze_blends
from zucai.predict.base import utc

DURING = "kickoff_passed_during_prediction"
FREEZE = "kickoff_passed_before_freeze"
REASONS = {DURING: "计算结束时已开赛", FREEZE: "报告冻结时已开赛"}
CODES = {text: code for code, text in REASONS.items()}
_FORECAST = {
    "probability_type",
    "model_probabilities",
    "score_matrix",
    "metadata",
    "team_strengths",
    "top_scores",
    "market",
    "ev",
    "half_full_time",
    "half_full_time_missing",
    "prospective_n",
    "prospective_verified",
}
_GOAL = {
    "score_matrix",
    "expected_home_goals",
    "expected_away_goals",
    "probabilities",
    "half_share",
    "half_share_reason_code",
    "absences",
    "t164_inputs",
    "t164_fit",
}


class OfflineClock(NamedTuple):
    training: datetime
    prediction: datetime
    write: datetime
    preflight: datetime
    commit: datetime

    @classmethod
    def parse(cls, values):
        times = [datetime.fromisoformat(value) for value in values]
        if len(times) != 5 or any(t.tzinfo is None for t in times) or times != sorted(times):
            raise ValueError("离线拨钟需要五个带时区、按先后排列的时间")
        return cls(*(t.astimezone(UTC) for t in times))


def started(batch, now):
    return {
        row["match_id"]
        for row in batch["predictions"]
        if row["status"] == "predicted" and utc(row["kickoff_utc"]) <= now
    }


def withdraw(batch, ids, code, checked, *, goal=None, absences=None):
    """Keep fixture and model provenance, removing all calculated values for these IDs."""
    if code == FREEZE:
        batch.setdefault("kickoff_checks_utc", [batch["generated_utc"]]).append(checked.isoformat())
    batch["generated_utc"] = checked.isoformat()
    withdrawn = [row for row in batch["predictions"] if row["match_id"] in ids]
    for row in withdrawn:
        if (
            row["status"] != "predicted"
            or not utc(batch["as_of_utc"]) < utc(row["kickoff_utc"]) <= checked
        ):
            raise ValueError("开球排除不在预测截点与检查时间之间")
        row.pop("experimental_blend", None)
        for key in _FORECAST:
            row.pop(key, None)
        row.update(
            status="excluded",
            reason=REASONS[code],
            market_reference=None,
            market_missing_reason=REASONS[code],
        )
        if goal is not None:
            row["reason_code"] = code
            for key in ("absences", "t164_inputs", "t164_fit"):
                if key in row:
                    row[key] = None
        if absences is not None:
            absences["matches"][row["match_id"]]["model_used"] = False
    if batch.get("formal_model") == DIXON_COLES:
        # Same T72 missing marker as an exclusion at cutoff. No pricing inputs
        # or protocol lookup are needed for withdrawn rows.
        freeze_blends({**batch, "predictions": withdrawn}, deployment=(None, None))
    if goal is not None:
        for variant in (goal, goal.get("absence_variant") or {}):
            for row in variant.get("predictions", ()):
                if row["match_id"] in ids:
                    row.update(
                        status="unavailable",
                        reason_code=code,
                        uses_league_prior={"home": False, "away": False},
                    )
                    for key in _GOAL.intersection(row):
                        row[key] = None


def validate_kickoffs(batch):
    """Recheck write time and every later revision, including on archive reads."""
    if batch.get("mode") != "prematch" or "formal_model" not in batch:
        return
    cutoff, generated = utc(batch["as_of_utc"]), utc(batch["generated_utc"])
    checks = batch.get("kickoff_checks_utc", [batch["generated_utc"]])
    if (
        not isinstance(checks, list)
        or not checks
        or ("kickoff_checks_utc" in batch and len(checks) < 2)
    ):
        raise ValueError("批次开球检查时间缺失")
    times = [utc(t) for t in checks]
    if times[-1] != generated or times[0] < cutoff or any(a >= b for a, b in pairwise(times)):
        raise ValueError("批次开球检查时间顺序不符")
    revisions = set(times[1:])
    for row in batch["predictions"]:
        code = CODES.get(row.get("reason"))
        if code is None and row.get("reason_code") not in REASONS:
            if row["status"] == "predicted" and utc(row["kickoff_utc"]) <= generated:
                raise ValueError("正式预测写出时已开赛")
            continue
        kickoff = utc(row["kickoff_utc"])
        blend = row.get("experimental_blend")
        if (
            (
                blend is not None
                and not (
                    batch["formal_model"] == DIXON_COLES
                    and isinstance(blend, dict)
                    and blend.get("model_name") == BLEND_MODEL_NAME
                    and blend.get("status") == "not_generated"
                )
            )
            or not cutoff < kickoff <= generated
            or code != (DURING if kickoff <= times[0] else FREEZE)
            or (batch["formal_model"] == GOAL_PRICING and row.get("reason_code") != code)
            or (batch["formal_model"] == DIXON_COLES and "reason_code" in row)
            or row["status"] != "excluded"
            or "market_reference" not in row
            or row["market_reference"] is not None
            or row.get("market_missing_reason") != REASONS[code]
            or any(row.get(key) is not None for key in _FORECAST | _GOAL)
        ):
            raise ValueError("开球排除原因、时间或预测内容不符")
        revisions.discard(next(t for t in times if t >= kickoff))
    if revisions:
        raise ValueError("报告冻结时间没有对应的新开球场次")


def retain_exclusions(formal, legacy):
    """Reapply the formal withdrawals to the Dixon-Coles background projection."""
    available = {r["match_id"] for r in legacy["predictions"] if r["status"] == "predicted"}
    for code in REASONS:
        ids = {row["match_id"] for row in formal["predictions"] if row.get("reason_code") == code}
        if ids & available:
            withdraw(legacy, ids & available, code, utc(formal["generated_utc"]))


def check_attachment_kickoffs(batch, rows, *, dixon=False):
    """Attachments use the parent's observation times, never their own later generation."""
    parent = {r["match_id"]: r for r in batch["predictions"]}
    for row in rows:
        source = parent.get(row["match_id"], {})
        expected = CODES.get(source.get("reason"))
        actual = CODES.get(row.get("reason")) if dixon else row.get("reason_code")
        if expected is None and actual not in REASONS:
            continue
        if dixon and row["status"] == "excluded" and actual is None:
            # The older model can independently lack a compatible league or fit.
            continue
        if (
            expected != actual
            or row["status"] == "predicted"
            or utc(row["kickoff_utc"]) != utc(source["kickoff_utc"])
        ):
            raise ValueError("附件开球时间或排除原因与正式批次不符")
