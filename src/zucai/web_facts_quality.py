"""Cumulative, prompt-specific T109 diagnostics from frozen collection and batch evidence."""

import logging
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from importlib.util import find_spec

from zucai.digest_context import jc_digest_batch
from zucai.forecast_archive import _path, _read, verify_forecasts
from zucai.forecast_coverage import read_coverage
from zucai.forecast_publication import publication_times
from zucai.report.render import load_batch
from zucai.scoreboard.score import instant
from zucai.web_research_archive import _run_id

LOG = logging.getLogger(__name__)
QUALITY_ROOT = "scoreboard/web_facts"
SUCCESS = {"ok", "no_info"}
SIDES = ("home", "away")


def read_reports(archive):
    reports = {}
    for path in sorted(_path(archive, QUALITY_ROOT).glob("*.json")):
        batch = _read(_path(archive, path.relative_to(archive).as_posix()))["batch"]
        if (
            path.stem != _run_id(batch["run_id"])
            or batch["mode"] not in {"trial", "daily"}
            or date.fromisoformat(batch["beijing_date"]).isoformat() != batch["beijing_date"]
            or not isinstance(batch["matches"], list)
        ):
            raise ValueError("联网事实费用台账无效")
        reports[batch["run_id"]] = batch
    return reports


def prior_spend(reports, mode, beijing_date):
    charges = []
    for batch in reports.values():
        if batch["mode"] != mode or (mode == "daily" and batch["beijing_date"] != beijing_date):
            continue
        try:
            charge = Decimal(batch["budget_used_usd"])
        except InvalidOperation as exc:
            raise ValueError("联网事实费用台账金额无效") from exc
        if not charge.is_finite() or charge < 0:
            raise ValueError("联网事实费用台账金额无效")
        charges.append(charge)
    return sum(charges, Decimal(0))


def _fraction(numerator, denominator):
    return numerator / denominator if denominator else None


def _rollup(batches):
    matches = [row for batch in batches for row in batch["matches"]]
    statuses = Counter(row["status"] for row in matches if row["status"])
    requested = [row for row in matches if row["requests"]]
    successful = sum(row["status"] in SUCCESS for row in requested)
    records = no_provenance = rejected = 0
    for row in matches:
        diagnostic = row["diagnostics"]
        records += diagnostic.get("records", 0)
        no_provenance += diagnostic.get("no_provenance_records", 0)
        rejected += diagnostic.get("rejected_terms", 0)

    costs = []
    for row in requested:
        estimates = [request["estimated_cost_usd"] for request in row["requests"]]
        if all(estimate is not None for estimate in estimates):
            costs.append(sum(map(Decimal, estimates)))
    total = sum(costs, Decimal(0))
    return {
        "requested_matches": len(requested),
        "provider_requests": sum(len(row["requests"]) for row in requested),
        "statuses": dict(sorted(statuses.items())),
        "parsed_matches": successful,
        "parse_success_rate": _fraction(successful, len(requested)),
        "player_records": records,
        "no_provenance_records": no_provenance,
        "no_provenance_rate": _fraction(no_provenance, records),
        "term_rejected_lines": rejected,
        "estimated_matches": len(costs),
        "estimated_cost_usd": str(total) if costs else None,
        "estimated_cost_per_match_usd": str(total / len(costs)) if costs else None,
        "both_without_foreign_names": sum(
            row["diagnostics"].get("both_without_foreign_names", False) for row in requested
        ),
    }


def _published_batch(stamped, published, kickoff, now):
    return stamped <= published < kickoff and published <= now


def _availability(archive, since, now):
    """Use immutable, publication-proven batches with a cutoff before kickoff."""
    latest, comparisons = {}, defaultdict(list)
    absences_present = False
    manifest = verify_forecasts(archive, allow_unknown_odds_time=True)
    if not manifest:
        return latest, comparisons, absences_present
    publications = publication_times(archive, manifest, require_legacy_history=False)

    def consider(rows, as_of, published):
        for match in rows:
            match_id = match.get("match_id")
            if not (match_id and match_id.startswith("jc:") and match.get("kickoff_utc")):
                continue
            kickoff = instant(match["kickoff_utc"])
            if since <= kickoff <= now and _published_batch(as_of, published, kickoff, now):
                if match_id not in latest or as_of > latest[match_id][0]:
                    latest[match_id] = (as_of, kickoff)

    for run in manifest["runs"].values():
        coverage_path = run.get("coverage_path")
        if coverage_path in publications:
            document = read_coverage(archive, run)
            published = instant(publications[coverage_path]["published_utc"])
            as_of = instant(document["as_of_utc"])
            consider((row for rows in document["jc"].values() for row in rows), as_of, published)
        for day, entry in run["forecasts"].items():
            path = entry["path"] + "/forecast.json"
            if path not in publications:
                continue
            batch = jc_digest_batch(
                load_batch(_path(archive, path), allow_unknown_odds_time=True),
                spillover=day in run.get("jc_extra_dates", ()),
            )
            if batch is None or batch.get("mode") != "prematch":
                continue
            as_of = instant(batch["as_of_utc"])
            published = instant(publications[path]["published_utc"])
            if coverage_path not in publications:
                consider(batch["predictions"], as_of, published)
            absences_path = entry.get("absences_path")
            if not absences_path or absences_path not in publications:
                continue
            document = _read(_path(archive, absences_path))
            if (
                document.get("schema_version") != 1
                or document.get("batch_id") != batch["batch_id"]
                or document.get("run_id") != run["run_id"]
                or instant(document["as_of_utc"]) != as_of
            ):
                raise ValueError("接口冻结缺阵批次与预测不符")
            absences_present = True
            published = instant(publications[absences_path]["published_utc"])
            for match in batch["predictions"]:
                key = match["match_id"]
                kickoff = instant(match["kickoff_utc"])
                if (
                    match.get("source") == "jc"
                    and _published_batch(as_of, published, kickoff, now)
                    and (absence := document["matches"].get(key))
                    and absence.get("match_id") == key
                    and absence.get("page")
                    and instant(absence["page"]["collected_utc"]) < as_of
                ):
                    comparisons[key, kickoff].append((as_of, absence))
    return latest, comparisons, absences_present


def _within_one(left, right):
    return abs(left - right) <= 1


def _known_missing(side):
    count = side["missing_n"]
    return count if side["status"] == "已列出" and type(count) is int and count >= 0 else None


def _paired_api(observations, comparisons, leagues, comparison_leagues):
    agreeing = pairs = 0
    for (match_id, kickoff), versions in observations.items():
        if leagues.get(match_id) not in comparison_leagues:
            continue
        # Pick the latest shared cutoff for each side independently.
        paired = set()
        for as_of, api in sorted(
            comparisons.get((match_id, kickoff), ()), key=lambda row: row[0], reverse=True
        ):
            eligible = [row for at, row in versions if at < as_of]
            if not eligible:
                continue
            web = eligible[-1]
            for side in SIDES:
                if side in paired:
                    continue
                left, right = _known_missing(api[side]), _known_missing(web[side])
                if left is not None and right is not None:
                    pairs += 1
                    agreeing += _within_one(left, right)
                    paired.add(side)
            if len(paired) == len(SIDES):
                break
    return pairs, agreeing


def _stability(observations):
    matches = stable = pairs = 0
    for records in observations.values():
        pair_results = []
        for (_, earlier), (_, later) in zip(records, records[1:], strict=False):
            endpoints = [
                (_known_missing(earlier[side]), _known_missing(later[side])) for side in SIDES
            ]
            if all(left is not None and right is not None for left, right in endpoints):
                pair_results.append(all(_within_one(left, right) for left, right in endpoints))
        if pair_results:
            pairs += len(pair_results)
            matches += 1
            stable += all(pair_results)
    return matches, stable, pairs


def _gate(value, enough, passed):
    return "未评估" if value is None or not enough else ("通过" if passed else "未通过")


def build_report(archive, current, past, records, now, comparison_leagues):
    batches = [*past.values(), current]
    prompt = current["prompt_version"], current["prompt_sha256"]
    matching_batches = [
        batch for batch in batches if (batch["prompt_version"], batch["prompt_sha256"]) == prompt
    ]
    metrics = _rollup(matching_batches)
    since = min(instant(batch["started_utc"]) for batch in matching_batches)
    try:
        cutoffs, comparisons, api_available = _availability(archive, since, now)
    except (KeyError, OSError, TypeError, ValueError):
        # Forecast evidence is optional to collection and spending reconciliation.
        LOG.warning("联网事实质量报表缺少可校验的预测批次证据")
        cutoffs, comparisons, api_available = {}, {}, False

    observations = defaultdict(list)
    for row in records:
        if row["status"] in SUCCESS and (row["prompt_version"], row["prompt_sha256"]) == prompt:
            key = row["match_id"], instant(row["kickoff_utc"])
            observations[key].append((instant(row["collected_utc"]), row))
    for versions in observations.values():
        versions.sort(key=lambda pair: (pair[0], pair[1]["run_id"]))

    caught = sum(
        any(at < cutoff for at, _ in observations.get((key, kickoff), ()))
        for key, (cutoff, kickoff) in cutoffs.items()
    )
    leagues = {
        row["match_id"]: row["league"] for batch in matching_batches for row in batch["matches"]
    }
    api_pairs, api_agreeing = _paired_api(observations, comparisons, leagues, comparison_leagues)
    stability_matches, stable, stability_pairs = _stability(observations)
    api_rate = _fraction(api_agreeing, api_pairs)
    stability_rate = _fraction(stable, stability_matches)
    trial = _rollup(batch for batch in matching_batches if batch["mode"] == "trial")
    parsed, missing_quote = trial["parse_success_rate"], trial["no_provenance_rate"]
    estimate = trial["estimated_cost_per_match_usd"]
    enough = trial["requested_matches"] >= 30
    api_reason = None
    if not api_available:
        api_reason = (
            "未评估（没有已发布的接口冻结件）"
            if find_spec("zucai.absences") is not None
            else "未评估（T112 未合并）"
        )

    return {
        "schema_version": 1,
        "generated_utc": now.isoformat(),
        "batch": current,
        "cumulative": _rollup(batches),
        "current_prompt": metrics,
        "current_prompt_trial": trial,
        "caught_before_last_cutoff": {
            "eligible_matches": len(cutoffs),
            "caught_matches": caught,
            "rate": _fraction(caught, len(cutoffs)),
        },
        "gates": {
            "parse_success": _gate(parsed, enough, parsed is not None and parsed >= 0.8),
            "no_provenance": _gate(
                missing_quote, enough, missing_quote is not None and missing_quote <= 0.2
            ),
            "estimated_cost": _gate(
                estimate, enough, estimate is not None and Decimal(estimate) <= Decimal("0.03")
            ),
            "six_leagues": {
                "teams": api_pairs,
                "within_one": api_agreeing,
                "rate": api_rate,
                "status": _gate(
                    api_rate, api_pairs >= 60, api_rate is not None and api_rate >= 0.7
                ),
                "reason": api_reason,
            },
            "repeated_collection": {
                "matches": stability_matches,
                "successful_repeat_matches": sum(
                    len(versions) >= 2 for versions in observations.values()
                ),
                "adjacent_pairs": stability_pairs,
                "stable_matches": stable,
                "rate": stability_rate,
                "status": _gate(
                    stability_rate,
                    stability_matches >= 20,
                    stability_rate is not None and stability_rate >= 0.7,
                ),
            },
        },
    }
