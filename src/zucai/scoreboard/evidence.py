"""Freeze previously available prospective evidence into new reports only."""

import math
from collections import defaultdict

from zucai.cloud_feeds import digest
from zucai.formal_model import DIXON_COLES
from zucai.national_team_scope import NATIONS, SCOPE_VERSION
from zucai.scoreboard.score import (
    instant,
    load_forecasts,
    prematch_rows,
    record_key,
    score_matches_forecast,
    summarize_scores,
)


def _national_version(row):
    if (
        row["league"] == NATIONS
        and (row.get("metadata") or {}).get("national_team_training") == SCOPE_VERSION
    ):
        return row.get("model_definition_id")
    return None


def _national_evidence(scored, latest, as_of):
    versions = {
        record_key(forecast["match_id"], forecast["batch_id"]): version
        for forecast in latest.values()
        if (version := _national_version(forecast))
    }
    rows = defaultdict(list)
    cutoff = instant(as_of)
    for score in scored:
        version = versions.get(score["record_id"])
        if (
            version is not None
            and score.get("model_definition_id") == version
            and instant(score["available_utc"]) <= cutoff
        ):
            rows[version].append(score)
    return {
        version: {
            "n": len(values),
            "model_ll": sum(row["model"]["log_loss"] for row in values) / len(values),
            "uniform_ll": sum(row["uniform"]["log_loss"] for row in values) / len(values),
        }
        for version, values in sorted(rows.items())
    }


def read_evidence(archive, as_of):
    from zucai.scoreboard.command import read_state

    scored, _, summary, _ = read_state(archive)
    if summary is None or any(
        instant(summary[k]) > instant(as_of) for k in ("generated_utc", "as_of_utc")
    ):
        return None
    forecasts = load_forecasts(archive, summary["as_of_utc"])
    latest = {r["match_id"]: r for r in prematch_rows(forecasts, summary["as_of_utc"])}
    # The Dixon–Coles trainer can only use its own prospective promotion evidence.
    scored = [
        row
        for row in scored
        if row.get("model_name") == DIXON_COLES
        and row["match_id"] in latest
        and score_matches_forecast(row, latest[row["match_id"]])
    ]
    active = [record_key(r["match_id"], r["batch_id"]) for r in latest.values()]
    probability = summarize_scores(scored, summary["as_of_utc"], active_keys=active)
    national = _national_evidence(scored, latest, summary["as_of_utc"])
    return {
        "summary_sha256": digest(archive / "scoreboard/summary.json"),
        "as_of_utc": summary["as_of_utc"],
        "generated_utc": summary["generated_utc"],
        "leagues": {
            league: {
                "n": values["n"],
                "model_ll": values["model"]["log_loss"],
                "uniform_ll": values["uniform"]["log_loss"],
            }
            for league, values in probability["leagues"].items()
        },
        **({"national_team_versions": national} if national else {}),
    }


def annotate_batch(batch, evidence):
    if evidence and (
        batch["mode"] != "prematch"
        or any(
            instant(evidence[k]) > instant(batch["as_of_utc"])
            for k in ("generated_utc", "as_of_utc")
        )
    ):
        evidence = None
    batch["prospective_evidence"] = evidence
    for row in batch["predictions"]:
        if row["status"] != "predicted":
            continue
        if version := _national_version(row):
            entry = (evidence or {}).get("national_team_versions", {}).get(version, {})
        else:
            entry = (evidence or {}).get("leagues", {}).get(row["league"], {})
        n, model, uniform = entry.get("n", 0), entry.get("model_ll"), entry.get("uniform_ll")
        valid = type(n) is int and n >= 0
        row["prospective_n"] = n if valid else 0
        row["prospective_verified"] = bool(
            valid
            and n >= 200
            and all(type(v) in (float, int) and math.isfinite(v) for v in (model, uniform))
            and model <= uniform
        )
