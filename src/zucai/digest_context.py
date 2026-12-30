"""Read-only facts for the daily presentation; no predictions, scoring or ticket decisions."""

import csv
import json
import re
from datetime import UTC, date, timedelta
from decimal import Decimal

from zucai.forecast_archive import _path
from zucai.forecast_kickoff import CODES
from zucai.formal_model import formal_row_context, frozen_formal_model
from zucai.scoreboard.score import instant, prematch_rows
from zucai.sources.sporttery import BEIJING, LEGACY_AUDIT_MONTH, paused_listing


def _table(archive, feed, name):
    path = f"state/{name}.jsonl"
    if path not in feed["files"]:
        return
    with _path(archive, path).open(encoding="utf-8") as stream:
        for line in stream:
            yield dict(zip(feed["columns"][name], json.loads(line), strict=True))


def archived_matches(archive, feed, *, additional_ids=()):
    teams = {row["id"]: row["name"] for row in _table(archive, feed, "teams")}
    matches = {
        row["match_id"]: {
            **row,
            "home": teams.get(row["home_team_id"]),
            "away": teams.get(row["away_team_id"]),
        }
        for row in _table(archive, feed, "matches")
        if row["source"] == "jc" or row["match_id"] in additional_ids
    }
    for row in _table(archive, feed, "results"):
        if row["match_id"] in matches:
            matches[row["match_id"]]["result"] = row
    return matches


def archived_sfc_issues(archive, feed, now):
    """Only source snapshots observed by the digest cutoff establish fixture presence."""
    states = []
    for name in sorted(feed["files"]):
        if name.startswith("state/sfc/"):
            issue = json.loads(_path(archive, name).read_bytes())["issue"]
            if issue.get("observed_utc") and instant(issue["observed_utc"]) <= instant(now):
                states.append((name, issue))
    return states


def audit_rows(archive, feed, name, now, *, all_shards=False):
    now = instant(now)
    start = week_start(now).astimezone(UTC).date()
    months = {
        (start + timedelta(days=offset)).strftime("%Y-%m")
        for offset in range((now.date() - start).days + 1)
    }
    paths = [f"state/audit/{name}/{month}.csv" for month in sorted(months)]
    if LEGACY_AUDIT_MONTH in months:
        paths.insert(0, f"state/audit/{name}.csv")
    if all_shards:
        paths = sorted(
            path
            for path in feed["files"]
            if path == f"state/audit/{name}.csv"
            or re.fullmatch(rf"state/audit/{re.escape(name)}/[0-9]{{4}}-[0-9]{{2}}\.csv", path)
        )
    paths = [path for path in paths if path in feed["files"]]
    if not paths:
        return None
    rows = []
    for path in paths:
        with _path(archive, path).open(encoding="utf-8", newline="") as stream:
            rows.extend(csv.DictReader(stream, strict=True))
    return [row for row in rows if row.get("captured_utc") and instant(row["captured_utc"]) <= now]


def frozen_rows(
    batches,
    matches,
    now,
    *,
    forecast_hashes=None,
    publications=None,
    kickoffs=None,
    published_jc=None,
):
    rows = []
    for _, path, batch in batches:
        for prediction in batch["predictions"]:
            row = {**matches.get(prediction["match_id"], {}), **prediction}
            row.update({k: batch[k] for k in ("batch_id", "generated_utc", "as_of_utc", "mode")})
            row.update(formal_row_context(batch))
            row["published_utc"] = (publications or {}).get(path, {}).get("published_utc")
            row["forecast_path"] = path
            if path in (forecast_hashes or {}):
                row["forecast_sha256"] = forecast_hashes[path]
            rows.append(row)
    latest = {}
    for row in prematch_rows(rows, now):
        match_id = row["match_id"]
        corrected = (kickoffs or {}).get(match_id)
        if corrected:
            if max(instant(row["published_utc"]), instant(row["generated_utc"])) >= instant(
                corrected
            ):
                continue
            row = dict(row, kickoff_utc=corrected)
        latest[match_id] = row
        # Keep the original freeze order for every other consumer. The sales table
        # can borrow only a matching JC prediction, in actual publication order.
        if published_jc is not None and match_id in matches and not row.get("sfc_only"):
            match = matches[match_id]
            sent = instant(row["published_utc"])
            if (
                all(row.get(k) == match.get(k) for k in ("source", "league", "home", "away"))
                and instant(row["generated_utc"]) <= sent
                and (
                    match_id not in published_jc
                    or sent > instant(published_jc[match_id]["published_utc"])
                )
            ):
                published_jc[match_id] = row
    observations = {
        row["match_id"]: row
        for row in sorted(rows, key=lambda r: (instant(r["generated_utc"]), r["batch_id"]))
    }
    return latest, observations


def earlier_model_rows(latest, current, exclusions, batch):
    """Only fill gaps for matches already under way when coverage was written."""
    if not batch:
        return {}
    frozen = instant(batch["generated_utc"])
    return {
        key: dict(row, formal_by=frozen_formal_model(row).fields())
        for key, row in latest.items()
        if key not in current
        and instant(row["kickoff_utc"]) <= frozen
        and not (
            key in exclusions and instant(row["as_of_utc"]) < instant(exclusions[key]["as_of_utc"])
        )
    }


def formal_report_context(batches, publications, now):
    """Determine switches from published prematch freezes visible to this edition."""
    visible = []
    for path, batch in batches:
        published = publications.get(path, {}).get("published_utc")
        if batch["mode"] != "prematch" or not published:
            continue
        generated, released = instant(batch["generated_utc"]), instant(published)
        if generated <= released <= now:
            visible.append((generated, released, path, batch))
    previous = frozen_formal_model({})
    current, change = None, None
    for _, released, _, current in sorted(visible, key=lambda row: row[:3]):
        model = frozen_formal_model(current)
        if not current.get("formal_fallback_reason") and model != previous:
            previous = model
            change = (released, model)
    return current or {}, change


def jc_digest_batch(batch, *, spillover=False):
    """An advance SFC freeze cannot establish full coverage of a JC day."""
    if batch.get("input", {}).get("scope") == "sfc_only":
        return None
    rows = [p for p in batch["predictions"] if not p.get("sfc_only")]
    inputs = batch.get("input", {})
    if spillover and "scope" not in inputs:
        # Earlier freezes identified partial days only in the verified run manifest.
        inputs = dict(
            inputs, scope="jc_spillover", jc_scope_match_ids=[r["match_id"] for r in rows]
        )
    if inputs.get("scope") == "jc_spillover":
        allowed = set(inputs["jc_scope_match_ids"])
        rows = [r for r in rows if r["match_id"] in allowed]
    return {**batch, "input": inputs, "predictions": rows}


def jc_coverage(now, catalog):
    """Whole Beijing kickoff days plus exact cross-midnight IDs of the covered sales days."""
    today = instant(now).astimezone(BEIJING).date()
    tomorrow = today + timedelta(days=1)
    days = {today: None, tomorrow: None}
    sales = [
        r
        for r in catalog or []
        if r.get("business_date") == tomorrow.isoformat()
        and r.get("jc_num")
        and instant(r["captured_utc"]) <= instant(now)
    ]
    for row in latest_catalog_rows(sales):
        kickoff = kickoff_day(row)
        if kickoff == tomorrow + timedelta(days=1):
            days.setdefault(kickoff, set()).add(row["match_id"])
    return days


def prediction_window(batches, now, catalog=None):
    coverage = jc_coverage(now, catalog)
    planned = sorted(d.isoformat() for d in coverage)
    successful = set()
    partial_ids = {}
    spillover = {day.isoformat(): ids for day, ids in coverage.items() if ids is not None}
    for _, _, batch in batches:
        if batch.get("mode") != "prematch" or instant(batch["generated_utc"]) > instant(now):
            continue
        inputs = batch.get("input", {})
        declared = inputs.get("kickoff_date_beijing")
        if declared not in planned or inputs.get("scope") == "sfc_only":
            continue
        if inputs.get("scope") == "jc_spillover":
            partial_ids.setdefault(declared, set()).update(inputs["jc_scope_match_ids"])
        else:
            successful.add(declared)
    successful.update(day for day, ids in spillover.items() if ids <= partial_ids.get(day, set()))
    return dict(
        planned_dates=planned,
        successful_dates=sorted(successful),
        spillover=spillover,
        partial_ids=partial_ids,
        missing_batch_dates=sorted(set(planned) - successful),
    )


def missing_jc_batch(window, day, match_id):
    return day in window["missing_batch_dates"] and match_id not in window.get(
        "partial_ids", {}
    ).get(day, ())


def kickoff_day(row):
    try:
        return instant(row.get("kickoff_utc")).astimezone(BEIJING).date()
    except (TypeError, ValueError):
        return None


def not_yet_on_sale(catalog, cutoff):
    """Only official Selling/2 evidence without an earlier successful sale qualifies."""
    paused, sold = set(), set()
    for row in catalog or ():
        if not row.get("match_id") or instant(row["captured_utc"]) > cutoff:
            continue
        if paused_listing(row):
            paused.add(row["match_id"])
        elif (
            row.get("matchStatus") == "Selling"
            and row.get("sellStatus") == row.get("retained") == "1"
        ):
            sold.add(row["match_id"])
    return paused - sold


def latest_catalog_rows(catalog):
    latest = {}
    for row in sorted(catalog or [], key=lambda r: instant(r["captured_utc"])):
        latest[row["business_date"], row["jc_num"]] = row
    return list(latest.values())


def scoped_catalog(catalog, now):
    """Latest catalog facts: this week's kickoffs and future fixtures, not business days.

    Unknown times retain only captures since the preceding Beijing Sunday, so
    missing timestamps never pull unrelated old audit history into the report.
    """
    if catalog is None:
        return None
    start = week_start(now)
    return [
        row
        for row in latest_catalog_rows(catalog)
        if (
            kickoff_day(row) >= start.astimezone(BEIJING).date()
            if kickoff_day(row) is not None
            else instant(row["captured_utc"]) >= start - timedelta(days=1)
        )
    ]


def skip_is_evidence(skipped, catalog):
    if not skipped or skipped.get("reason") not in {
        "sell_status_not_1",
        "match_status_not_selling",
        "no_fixed_odds",
        "no_selling_fixed_pool",
        "no_valid_fixed_quotes",
    }:
        return False
    try:
        capture = instant(skipped["captured_utc"])
        return capture == instant(catalog["captured_utc"]) and (
            kickoff_day(catalog) is None or capture < instant(catalog["kickoff_utc"])
        )
    except (TypeError, ValueError, KeyError):
        return False


MODEL_SCOPE_REASON = "缺少同来源同联赛的模型"


def frozen_exclusions(batches, now, *, kickoffs=None):
    """Latest documented reason, including an old exclusion explained by a known delay."""
    now = instant(now)
    found = {}
    postponed = set()
    kickoffs = kickoffs or {}
    for _, path, batch in batches:
        if batch.get("mode") != "prematch":
            continue
        generated = instant(batch["generated_utc"])
        if generated > now:
            continue
        cutoff = instant(batch["as_of_utc"])
        for row in batch["predictions"]:
            reason = row.get("reason")
            if row.get("status") == "predicted" or not isinstance(reason, str) or not reason:
                continue
            if not row.get("kickoff_utc"):
                continue
            match_id = row["match_id"]
            original = instant(row["kickoff_utc"])
            kickoff = instant(kickoffs.get(match_id, row["kickoff_utc"]))
            if not cutoff <= generated < kickoff:
                continue
            # A time-dependent exclusion can explain a known delay even when
            # the old kickoff had already passed when that batch was frozen.
            historical_reason = None
            if original < kickoff:
                if reason == "预测截点时已开赛" and original <= cutoff:
                    historical_reason = "原批次截点已过原定开球时间"
                elif reason in CODES and cutoff < original <= generated:
                    historical_reason = f"原批次{reason}"
                elif reason == "当前场次状态不适用于赛前预测":
                    historical_reason = "原批次按当时比赛状态排除"
            if historical_reason:
                postponed.add(match_id)
                reason = f"{historical_reason}，赛程推迟后暂无有效赛前预测"
            elif generated >= original:
                continue
            key = (cutoff, generated, batch["batch_id"])
            if match_id not in found or key > found[match_id][0]:
                found[match_id] = (
                    key,
                    {
                        "reason": reason,
                        "batch_id": batch["batch_id"],
                        "as_of_utc": batch["as_of_utc"],
                        "forecast_path": path,
                    },
                    row,
                    historical_reason,
                )
    exclusions = {}
    for match_id, (_, evidence, row, historical_reason) in found.items():
        if match_id in postponed:
            # Use the same selected evidence and source in both report sections.
            display_row = dict(
                row,
                kickoff_utc=kickoffs[match_id],
                forecast_path=evidence["forecast_path"],
                reason=evidence["reason"],
            )
            if historical_reason and row.get("market_missing_reason") == row["reason"]:
                display_row["market_missing_reason"] = historical_reason
            evidence["postponed_row"] = display_row
        exclusions[match_id] = evidence
    return exclusions


def catalog_gaps(
    catalog,
    skipped,
    predicted_ids,
    observations,
    *,
    window=None,
    known_ids=(),
    exclusions=None,
):
    """Only a preserved catalog proves absence, never a hole in a numeric sequence."""
    if catalog is None:
        return None
    by_number = {}
    for row in sorted(catalog, key=lambda r: r["captured_utc"]):
        by_number[row["business_date"], row["jc_num"]] = row
    explanations = {}
    for row in sorted(skipped or [], key=lambda r: r["captured_utc"]):
        explanations[row["business_date"], row["jc_num"], row["match_id"]] = row
    gaps = []
    for key, row in sorted(by_number.items()):
        if row["match_id"] in predicted_ids:
            continue
        skipped_row = explanations.get((*key, row["match_id"]))
        skipped_row = skipped_row if skip_is_evidence(skipped_row, row) else None
        exclusion = (exclusions or {}).get(row["match_id"])
        # A later sync rejection does not explain an already stored fixture.
        reason_known = exclusion is not None or (
            skipped_row is not None and row["match_id"] not in known_ids
        )
        observed = observations.get(row["match_id"])
        reason = (
            skipped_row["reason"]
            if skipped_row
            else "no_prematch"
            if observed or row["match_id"] in known_ids
            else "unknown"
        )
        day = kickoff_day(row)
        # A sync skip record decides the class; a frozen reason is listed beside it.
        if skipped_row is None and exclusion and exclusion["reason"] == MODEL_SCOPE_REASON:
            category = "out_of_scope"
        else:
            category = "missing" if reason_known else "unexplained"
        expected = None
        missing_batch = False
        if window is not None:
            if day is None:
                category = "unknown_window"
            elif day > date.fromisoformat(max(window["planned_dates"])) or (
                day.isoformat() in window.get("spillover", {})
                and row["match_id"] not in window["spillover"][day.isoformat()]
            ):
                category = "outside_window"
                expected = (day - timedelta(days=1)).isoformat()
            else:
                missing_batch = missing_jc_batch(window, day.isoformat(), row["match_id"])
        gaps.append(
            {
                **row,
                "confirmed": category in {"missing", "unexplained"},
                "reason": reason,
                "reason_known": reason_known,
                "skip_evidence": skipped_row,
                "frozen_exclusion": exclusion,
                "category": category,
                "kickoff_date_beijing": day.isoformat() if day else None,
                "expected_window_date": expected,
                "batch_missing": missing_batch,
            }
        )
    return gaps


def pending_tickets(ledger, now):
    result = {account: [] for account in "ABCDE"}
    for ticket in ledger:
        if (
            ticket.get("record_type") != "ticket"
            or ticket["threshold"] != "1.05"
            or instant(ticket["decision_utc"]) > now
        ):
            continue
        settled = ticket.get("settlement") or {}
        if settled.get("settled_utc") and instant(settled["settled_utc"]) <= now:
            continue
        kickoffs = [leg.get("kickoff_utc") for leg in ticket["legs"]]
        first = min(map(instant, kickoffs)) if kickoffs and all(kickoffs) else None
        phase = "unknown" if first is None else "upcoming" if first > now else "started"
        result[ticket["account"]].append(
            {
                "record_id": ticket["record_id"],
                "phase": phase,
                "earliest_kickoff_utc": first.isoformat() if first else None,
            }
        )
    return result


def settled_since(previous, ledger, now):
    current = {
        row["record_id"]: row
        for row in ledger
        if row.get("record_type") == "ticket" and row["threshold"] == "1.05"
    }
    result = {}
    for account, pending in previous["pending"].items():
        outcomes = []
        for row in pending:
            ticket = current.get(row["record_id"], {})
            settlement = ticket.get("settlement") or {}
            if settlement.get("settled_utc") and instant(settlement["settled_utc"]) <= now:
                outcomes.append(settlement)
        result[account] = dict(
            previous=len(pending),
            upcoming=sum(r["phase"] == "upcoming" for r in pending),
            started=sum(r["phase"] == "started" for r in pending),
            unknown=sum(r["phase"] == "unknown" for r in pending),
            settled=len(outcomes),
            won=sum(r["status"] == "won" for r in outcomes),
            lost=sum(r["status"] == "lost" for r in outcomes),
            profit=float(sum((Decimal(str(r["profit"])) for r in outcomes), Decimal(0))),
        )
    return result


def week_start(now):
    local = now.astimezone(BEIJING)
    return (local - timedelta(days=local.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )


def observed_result(row, now):
    result = row.get("result") or {}
    return (
        result
        if (
            result.get("available_utc")
            and instant(result["available_utc"]) <= now
            and result.get("home_goals") is not None
            and result.get("away_goals") is not None
        )
        else None
    )


def observed_results(matches):
    """The same archived identities/result observations used by the scoreboard."""
    return {
        key: {
            "home_goals": None,
            "away_goals": None,
            "available_utc": None,
            "available_source": None,
            **row,
            **row.get("result", {}),
        }
        for key, row in matches.items()
    }
