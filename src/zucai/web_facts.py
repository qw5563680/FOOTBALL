"""Collect search-sourced prematch absences and lineup mentions in GitHub Actions."""

import argparse
import csv
import json
import logging
import os
import re
from collections import Counter, defaultdict
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile

from zucai import web_facts_quality
from zucai.cloud_feeds import archive_info
from zucai.digest_context import _table, audit_rows
from zucai.forecast_archive import _path, _read
from zucai.scoreboard.score import instant
from zucai.sources.apif_aliases import binding_scope_allows
from zucai.sources.football_data import CONFIG_ROOT
from zucai.sources.sporttery import BEIJING
from zucai.web_facts_parser import annotated_report, empty_sides, load_prompts, parse_facts
from zucai.web_research import CostBudget, _positive_decimal
from zucai.web_research_archive import _json_bytes, _run_id, _sha
from zucai.web_research_provider import DeepSeek, ProviderError
from zucai.web_research_targets import (
    SIDES,
    _identity_alias_config,
    _sale_identities,
    _scope_matches_squad,
)

LOG = logging.getLogger(__name__)
CONFIG = CONFIG_ROOT / "web_facts.json"
FACTS_ROOT = "web_research/facts"
SIX_LEAGUES = {39: "英超", 140: "西甲", 135: "意甲", 78: "德甲", 61: "法甲", 88: "荷甲"}
SUCCESS = {"ok", "no_info"}
MAX_MATCHES = 20
MANUAL_MAX_MATCHES = 10
COMPARISON_MATCHES = 5
MAX_LEAD = timedelta(hours=36)
MIN_LEAD = timedelta(minutes=20)
RUN_TIME_BUDGET = timedelta(minutes=8)
REQUEST_MARGIN = timedelta(seconds=90)
# Search results add provider-side input tokens beyond the submitted JSON.
MIN_SEARCH_RESERVE = Decimal("0.015")
_FOREIGN = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿĀ-ž\u0400-\u052f\u3040-\u30ff\uac00-\ud7af]")
_HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]")
_MATCH_ID = re.compile(r"jc:[0-9]+")


@dataclass(frozen=True)
class Candidate:
    match_id: str
    league: str
    kickoff: datetime
    home_names: list[str]
    away_names: list[str]

    @property
    def material(self):
        return {
            "league": self.league,
            "home_names": self.home_names,
            "away_names": self.away_names,
            "kickoff_beijing": self.kickoff.astimezone(BEIJING).isoformat(),
            "kickoff_utc": self.kickoff.isoformat(),
        }


def _utc_now():
    return datetime.now(UTC)


def _foreign_name(name):
    return bool(_FOREIGN.search(name) and not _HAN.search(name))


def _load_config(path):
    config = _read(path)
    if (
        set(config)
        != {"enabled", "enabled_at_utc", "daily_max_cost", "trial_max_cost", "max_matches"}
        or type(config["enabled"]) is not bool
        or type(config["max_matches"]) is not int
        or not 1 <= config["max_matches"] <= MAX_MATCHES
    ):
        raise ValueError("联网事实配置无效")
    enabled_at = config["enabled_at_utc"]
    if enabled_at is not None:
        instant(enabled_at)
    if config["enabled"] and enabled_at is None:
        raise ValueError("联网事实每日开启需登记开启时间")
    for field in ("daily_max_cost", "trial_max_cost"):
        if type(config[field]) is bool:
            raise ValueError("联网事实费用上限必须为数字")
        _positive_decimal(config[field])
    return config


def due(kickoff, now, last_success):
    lead = kickoff - now
    if not MIN_LEAD <= lead <= MAX_LEAD:
        return False
    if last_success is None:
        return True
    age = now - last_success
    return (lead <= timedelta(hours=30) and age > timedelta(hours=12)) or (
        lead <= timedelta(hours=6) and age > timedelta(hours=3)
    )


def _english_names(archive, feed, bindings, now):
    owners = Counter(binding for aliases in bindings.values() for binding in aliases)
    observed = defaultdict(set)
    for provider in ("apif", "fdorg"):
        relative = f"state/audit/{provider}_unmatched_teams.csv"
        if relative not in feed["files"]:
            continue
        with _path(archive, relative).open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                binding = f"{provider}:{row.get('league')}:team:{row.get('team_id')}"
                label = row.get("english_name")
                stamp = row.get("first_seen_utc")
                if (
                    owners[binding] == 1
                    and label
                    and label.isprintable()
                    and _FOREIGN.search(label)
                    and stamp
                    and instant(stamp) <= now
                ):
                    observed[binding].add(label)
    return {binding: names.pop() for binding, names in observed.items() if len(names) == 1}


def _approved_names(team_name, league, registry, unique_names, now, kickoff, observed):
    names = [team_name]
    for label in observed:
        if _scope_matches_squad(label, team_name, {}):
            names.append(label)
    if unique_names[team_name] != 1:
        return names
    for provider, competitions in registry.items():
        for source_league, entries in competitions.items():
            for key, row in entries.items():
                if row.get("status") not in {"approved", "auto_verified"}:
                    continue
                if row.get("canonical") != team_name:
                    continue
                label = key if provider in {"jc", "fd"} else row.get("name")
                scope = row.get("binding_scope") or {}
                if (
                    not label
                    or not label.isprintable()
                    or not _FOREIGN.search(label)
                    or not _scope_matches_squad(label, team_name, scope)
                    or ("approved_utc" in row and instant(row["approved_utc"]) > now)
                    or not binding_scope_allows(row, league, kickoff_utc=kickoff.isoformat())
                    or (provider == "jc" and source_league != league)
                ):
                    continue
                names.append(label)
    return list(dict.fromkeys(names))


def _listed(archive, feed, now):
    """Use the latest complete official list. T70 separately requires live sale evidence."""
    sync = feed.get("collection", {}).get("jc", {})
    stamp = sync.get("schedule_updated_utc")
    if sync.get("schedule_status") != "complete" or not stamp or instant(stamp) > now:
        return {}
    captured = instant(stamp)
    rows = [
        row
        for row in audit_rows(archive, feed, "jc_catalog", now, all_shards=True) or ()
        if instant(row["captured_utc"]) == captured
    ]
    ids = Counter(row["match_id"] for row in rows)
    slots = Counter((row["business_date"], row["jc_num"]) for row in rows)
    return {
        row["match_id"]: row
        for row in rows
        if row["match_id"]
        and row["jc_num"]
        and ids[row["match_id"]] == slots[row["business_date"], row["jc_num"]] == 1
        and row["matchStatus"] == "Selling"
        and row["sellStatus"] in {"1", "2"}
        and row["has_fixed_odds"] == "1"
        and row["kickoff_utc"]
        and now < instant(row["kickoff_utc"])
    }


def select_candidates(archive, now, history, *, max_matches):
    """Require a listed fixture and its matching stored identity, independently of forecasts."""
    feed = archive_info(archive)
    sales = _listed(archive, feed, now)
    if not sales:
        return []
    matches = {
        row["match_id"]: row for row in _table(archive, feed, "matches") if row["match_id"] in sales
    }
    teams = {row["id"]: row for row in _table(archive, feed, "teams")}
    identities = _sale_identities(sales, matches, teams)
    prior = {}
    for row in history:
        if row["status"] in SUCCESS and (at := instant(row["collected_utc"])) <= now:
            key = row["match_id"], instant(row["kickoff_utc"])
            if key not in prior or at > prior[key]:
                prior[key] = at

    registry = _identity_alias_config()
    unique_names = Counter(team["name"] for team in teams.values())
    bindings = {
        key: tuple(
            alias
            for alias in dict.fromkeys(json.loads(team["aliases"] or "[]"))
            if alias.startswith(("apif:", "fdorg:")) and ":team:" in alias
        )
        for key, team in teams.items()
    }
    observed = _english_names(archive, feed, bindings, now)
    ordered = sorted(
        identities.values(),
        key=lambda row: (
            row["league"] in SIX_LEAGUES.values(),
            instant(row["kickoff_utc"]),
            row["match_id"],
        ),
    )
    selected = []
    comparisons = 0
    for row in ordered:
        if len(selected) >= max_matches:
            break
        match_id, league, kickoff = row["match_id"], row["league"], instant(row["kickoff_utc"])
        if not _MATCH_ID.fullmatch(match_id) or not due(
            kickoff, now, prior.get((match_id, kickoff))
        ):
            continue
        if league in SIX_LEAGUES.values():
            if comparisons == COMPARISON_MATCHES:
                break
            comparisons += 1
        home, away = [
            _approved_names(
                row[side],
                league,
                registry,
                unique_names,
                now,
                kickoff,
                [observed[key] for key in bindings[row[f"{side}_team_id"]] if key in observed],
            )
            for side in SIDES
        ]
        selected.append(Candidate(match_id, league, kickoff, home, away))
    return selected


def _history(archive):
    history = []
    for path in sorted(_path(archive, FACTS_ROOT).glob("*/*/*.json")):
        relative = path.relative_to(archive).as_posix()
        path = _path(archive, relative)
        if path.name.endswith(".raw.json"):
            if not path.with_name(path.name.removesuffix(".raw.json") + ".json").is_file():
                raise ValueError("联网事实原件缺少冻结记录")
            continue
        record = _read(path)
        kickoff, collected = (instant(record[key]) for key in ("kickoff_utc", "collected_utc"))
        if (
            record["schema_version"] != 1
            or path.stem != _run_id(record["run_id"])
            or not _MATCH_ID.fullmatch(record["match_id"])
            or record["match_id"].replace(":", "-") != path.parent.name
            or path.parent.parent.name != kickoff.astimezone(BEIJING).date().isoformat()
            or collected >= kickoff
        ):
            raise ValueError("联网事实冻结记录身份或时间无效")
        history.append(record)
    return history


def _write_once(path, payload, *, before=None):
    """Finish the complete file off-path before an exclusive, atomic link."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent) as temporary:
        temporary.write(payload)
        temporary.flush()
        if before is not None and not before():
            return False
        os.link(temporary.name, path)
    return True


def _save_record(archive, candidate, record, raw, clock, rollback):
    kickoff = candidate.kickoff
    day = kickoff.astimezone(BEIJING).date().isoformat()
    match_directory = candidate.match_id.replace(":", "-")
    stem = f"{FACTS_ROOT}/{day}/{match_directory}/{record['run_id']}"
    path = _path(archive, f"{stem}.json")
    raw_path = _path(archive, f"{stem}.raw.json")

    def before():
        return instant(clock()) < kickoff

    raw_payload = _json_bytes(raw) if raw else None
    payload = _json_bytes({**record, "raw_sha256": _sha(raw_payload) if raw_payload else None})
    raw_written = False
    record_written = False
    try:
        if raw_payload:
            raw_written = _write_once(raw_path, raw_payload, before=before)
            if not raw_written:
                return False
        record_written = _write_once(path, payload, before=before)
        if record_written:
            if raw_written:
                rollback.callback(raw_path.unlink, missing_ok=True)
            rollback.callback(path.unlink, missing_ok=True)
        return record_written
    finally:
        if raw_written and not record_written:
            raw_path.unlink()


def _record(candidate, run_id, at, version, prompt_sha, outcome):
    return {
        "schema_version": 1,
        "match_id": candidate.match_id,
        "run_id": run_id,
        "kickoff_utc": candidate.kickoff.isoformat(),
        "collected_utc": at.isoformat(),
        "prompt_version": version,
        "prompt_sha256": prompt_sha,
        **outcome,
    }


def _failure(status, *, budget_reason=None):
    record = {"status": status, "truncated": False, "lineups": [], **empty_sides(status)}
    if budget_reason:
        record["budget_reason"] = budget_reason
    return record


def _request(budget, phase, reserve, call, requests, raw):
    previous = budget.requests
    step, stop, error = budget.request(reserve, call, web_research=phase == "research")
    if budget.requests == previous:
        return step, stop, error
    evidence = {"phase": phase, "estimated_cost_usd": None, "billed_cost": "接口未提供"}
    if step is not None:
        if step.estimated_cost is not None:
            evidence["estimated_cost_usd"] = str(step.estimated_cost)
        if step.billed_cost is not None:
            evidence["billed_cost"] = step.usage.get("billed_cost", str(step.billed_cost))
            evidence["billed_currency"] = step.billed_currency
        raw[phase] = step.raw
    elif error:
        raw[phase] = {"error": error}
        evidence["error_code"] = error["code"]
        evidence["http_status"] = error["http_status"]
    requests.append(evidence)
    return step, stop, error


def _failure_status(error):
    return f"provider_failed:{error['http_status'] or error['code']}"


def _collect(candidate, client, budget, clock, started, run_id, prompts, requests, raw):
    _, _, research_prompt, repair_prompt = prompts
    material = candidate.material
    research, stop, error = _request(
        budget,
        "research",
        max(MIN_SEARCH_RESERVE, client.facts_research_reserve(research_prompt, material)),
        lambda: client.facts_research(research_prompt, material),
        requests,
        raw,
    )
    at = instant(clock())
    if at > started + RUN_TIME_BUDGET:
        return at, _failure("budget_exhausted", budget_reason="time"), {}
    if error:
        return at, _failure(_failure_status(error)), {}
    if research is None:
        return at, _failure("budget_exhausted", budget_reason="cost"), {}

    def parse(repair=None):
        result = parse_facts(
            research,
            material,
            match_id=candidate.match_id,
            run_id=run_id,
            collected_utc=at.isoformat(),
            repair=repair,
        )
        diagnostics = result.pop("diagnostics")
        return at, result, diagnostics

    collected = parse()
    if collected[1]["status"] != "unparsed:no_valid_lines" or collected[1]["truncated"] or stop:
        return collected
    now = instant(clock())
    if (
        now >= candidate.kickoff
        or min(started + RUN_TIME_BUDGET, candidate.kickoff) - now < REQUEST_MARGIN
    ):
        return collected
    report = annotated_report(research)
    repair, _, error = _request(
        budget,
        "repair",
        client.facts_repair_reserve(repair_prompt, report),
        lambda: client.facts_repair(repair_prompt, report),
        requests,
        raw,
    )
    if repair is None and not error:
        return collected
    at = instant(clock())
    if at > started + RUN_TIME_BUDGET:
        return at, _failure("budget_exhausted", budget_reason="time"), {}
    if error:
        return at, _failure(_failure_status(error)), collected[2]
    return parse(repair)


def run(
    archive,
    run_id,
    *,
    config=CONFIG,
    manual=False,
    max_matches=None,
    max_cost=None,
    clock=_utc_now,
    client=None,
):
    """Return whether this invocation added archive files."""
    config = _load_config(Path(config))
    if not manual and not config["enabled"]:
        return False
    started = instant(clock())
    if manual:
        if type(max_matches) is not int or not 1 <= max_matches <= MANUAL_MAX_MATCHES:
            raise ValueError("手动试跑场数须在 1 至 10 场之间")
        requested_limit = _positive_decimal(max_cost)
    else:
        if max_matches is not None or max_cost is not None:
            raise ValueError("每日联网事实采集从配置文件读取场数和费用上限")
        if started < instant(config["enabled_at_utc"]):
            return False
        max_matches = config["max_matches"]
        requested_limit = _positive_decimal(config["daily_max_cost"])

    run_id, archive = _run_id(run_id), Path(archive).resolve()
    report_path = _path(archive, f"{web_facts_quality.QUALITY_ROOT}/{run_id}.json")
    if report_path.exists():
        return False
    prompts = load_prompts()
    version, prompt_sha, _, _ = prompts
    history = _history(archive)
    past = web_facts_quality.read_reports(archive)
    if any(row["run_id"] not in past for row in history):
        raise ValueError("联网事实冻结记录缺少费用台账")
    candidates = select_candidates(archive, started, history, max_matches=max_matches)
    if not candidates:
        return False

    mode = "trial" if manual else "daily"
    day = started.astimezone(BEIJING).date().isoformat()
    cap = _positive_decimal(config[f"{mode}_max_cost"])
    spent = web_facts_quality.prior_spend(past, mode, day)
    limit = min(requested_limit, cap - spent)
    budget = CostBudget(limit) if limit > 0 else None
    with ExitStack() as rollback:
        entries, new_rows = [], []
        late = 0
        for candidate in candidates:
            at = instant(clock())
            if at >= candidate.kickoff:
                late += 1
                continue
            raw, requests, diagnostics = {}, [], {}
            if at > started + RUN_TIME_BUDGET - REQUEST_MARGIN:
                outcome = _failure("budget_exhausted", budget_reason="time")
            elif candidate.kickoff - at < MIN_LEAD:
                continue
            elif (
                budget is None
                or budget.charged + budget.reserved + MIN_SEARCH_RESERVE > budget.limit
            ):
                outcome = _failure("budget_exhausted", budget_reason="cost")
            else:
                if client is None:
                    client = DeepSeek()
                at, outcome, diagnostics = _collect(
                    candidate, client, budget, clock, started, run_id, prompts, requests, raw
                )
            entry = {
                "match_id": candidate.match_id,
                "league": candidate.league,
                "status": outcome["status"],
                "requests": requests,
                "diagnostics": {
                    **diagnostics,
                    "both_without_foreign_names": not (
                        len(candidate.home_names) > 1
                        or len(candidate.away_names) > 1
                        or any(
                            _foreign_name(name)
                            for name in candidate.home_names + candidate.away_names
                        )
                    ),
                },
            }
            if outcome.get("budget_reason"):
                entry["budget_reason"] = outcome["budget_reason"]
            row = _record(candidate, run_id, at, version, prompt_sha, outcome)
            if at >= candidate.kickoff or not _save_record(
                archive, candidate, row, raw, clock, rollback
            ):
                late += 1
                entry["status"] = None
                entry["diagnostics"] = {
                    "both_without_foreign_names": entry["diagnostics"][
                        "both_without_foreign_names"
                    ],
                }
            else:
                new_rows.append(row)
            entries.append(entry)
        if not entries:
            return False

        used = budget.charged + budget.reserved if budget else Decimal(0)
        batch = {
            "run_id": run_id,
            "mode": mode,
            "started_utc": started.isoformat(),
            "beijing_date": day,
            "prompt_version": version,
            "prompt_sha256": prompt_sha,
            "budget_limit_usd": str(max(Decimal(0), limit)),
            "budget_used_usd": str(used),
            "late_matches": late,
            "matches": entries,
        }
        document = web_facts_quality.build_report(
            archive, batch, past, history + new_rows, instant(clock()), SIX_LEAGUES.values()
        )
        _write_once(report_path, _json_bytes(document))
        rollback.pop_all()
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--manual", action="store_true")
    parser.add_argument("--max-matches", type=int)
    parser.add_argument("--max-cost")
    args = parser.parse_args(argv)
    if os.environ.get("GITHUB_ACTIONS") != "true":
        parser.error("联网事实采集入口只在 GitHub Actions 中运行")
    try:
        wrote = run(
            args.archive,
            args.run_id,
            config=args.config,
            manual=args.manual,
            max_matches=args.max_matches,
            max_cost=args.max_cost,
        )
    except ProviderError as exc:
        LOG.error("联网事实采集未启动（%s）", exc.code)
        return 1
    except (OSError, KeyError, ValueError, TypeError):
        LOG.error("联网事实采集未完成，配置或归档校验失败")
        return 1
    if output := os.environ.get("GITHUB_OUTPUT"):
        with Path(output).open("a", encoding="utf-8") as stream:
            stream.write(f"facts_written={str(wrote).lower()}\n")
    if wrote and (summary := os.environ.get("GITHUB_STEP_SUMMARY")):
        with Path(summary).open("a", encoding="utf-8") as stream:
            stream.write(
                f"联网赛前事实质量报表：`{web_facts_quality.QUALITY_ROOT}/{args.run_id}.json`\n"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
