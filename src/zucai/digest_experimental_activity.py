"""Read-only daily activity of the technical models from the frozen experiment archive."""

from datetime import timedelta

from zucai.predict.experiments.parallel import TECHNICAL_NAMES, specifications
from zucai.scoreboard.experimental import load_experiments
from zucai.scoreboard.score import instant, prematch_rows, publication_reason
from zucai.sources.sporttery import BEIJING


def activity(archive, manifest, at, *, publications=None):
    """Return experiment detail and digest header warnings.

    A date comes from the confirmed publication, not the target's kickoff date.
    A zero requires an explicit outcome for a supported, still-open fixture.
    """
    at = instant(at)
    rows, audit = load_experiments(archive, manifest, at, publications=publications)
    if not rows and not audit:
        return [], []

    scope = {(name, league) for name, _, _, league, _ in specifications()}
    technical = [row for row in rows if (row["model_name"], row["league"]) in scope]
    predicted_dates = {name: set() for name in TECHNICAL_NAMES}
    zero_dates = {name: set() for name in TECHNICAL_NAMES}
    for row in prematch_rows(technical, at, by_model=True):
        date = instant(row["published_utc"]).astimezone(BEIJING).date()
        predicted_dates[row["model_name"]].add(date)
    for row in technical:
        if row["status"] == "predicted" or row["fallback_reason"] == "unsupported_league":
            continue
        if publication_reason(row, at):
            continue
        if not (
            instant(row["as_of_utc"]) <= instant(row["generated_utc"]) < instant(row["kickoff_utc"])
        ):
            continue
        date = instant(row["published_utc"]).astimezone(BEIJING).date()
        zero_dates[row["model_name"]].add(date)

    day = at.astimezone(BEIJING).date()
    window = {day - timedelta(days=offset) for offset in range(3)}
    lines = ["", "### 出预测记录", ""]
    alerts = []
    for name in TECHNICAL_NAMES:
        latest = max(predicted_dates[name], default=None)
        if latest is None:
            lines.append(f"- `{name}` 未找到可核实的赛前预测。")
        else:
            lines.append(f"- `{name}` 最近一次赛前预测发布日：{latest}（北京时间）。")
        if window <= zero_dates[name] - predicted_dates[name]:
            alerts.append(f"实验模型 `{name}` 连续 3 天的已核实批次均无赛前预测（北京时间）。")
    return [*lines, ""], alerts
