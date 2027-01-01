"""Build an append-only scorecard from verified, already frozen scoring evidence."""

import hashlib
import json
import logging
import re
from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from zucai.cloud_feeds import digest, restore_feeds
from zucai.digest_context import audit_rows
from zucai.forecast_archive import MANIFEST, _path, verify_forecasts
from zucai.forecast_publication import _validated_receipt, publication_times
from zucai.formal_model import GOAL_PRICING, frozen_formal_model
from zucai.frozen_models import frozen_batch_path, load_frozen_batch, load_old_batch
from zucai.predict.goal_pricing.t150_report import strict_prediction, weekly_impact
from zucai.scoreboard.command import _read_markets, read_state
from zucai.scoreboard.score import (
    instant,
    load_forecasts,
    prematch_rows,
    read_results,
    record_key,
    result_reason,
    score_matches_forecast,
)
from zucai.scoreboard.weekly_metrics import (
    BOOTSTRAP,
    POOLS,
    archived_scores,
    odds_scores,
    probability_scores,
    read_odds,
    shadow_scores,
    summarize,
)
from zucai.scoreboard.weekly_render import ODDS_RULE, render
from zucai.sources.base import _atomic_write
from zucai.sources.sporttery import BEIJING

LOG = logging.getLogger(__name__)
DIRECTORY = "scoreboard/weekly"
STEM = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})(?:-([2-9]|[1-9][0-9]+))?")
# By then the last matches of the week are over and a run that scores has collected them.
READY = timedelta(hours=4)


def parse_day(value):
    day = date.fromisoformat(value)
    if value != day.isoformat() or day.weekday() != 4:
        raise ValueError("期末日期须为北京时间周五，格式 YYYY-MM-DD")
    return day


def dispatch_options(value):
    options = json.loads(value or "{}")
    keys = {"weekly_end", "weekly_reissue"}
    if not isinstance(options, dict):
        raise ValueError("scoreboard 选项须为 JSON 对象")
    if not keys.intersection(options):
        return None, False
    if options.keys() - keys:
        raise ValueError("scoreboard 选项只接受 weekly_end、weekly_reissue")
    reissue = options.get("weekly_reissue", False)
    if type(reissue) is not bool or ("weekly_end" not in options and "weekly_reissue" in options):
        raise ValueError("weekly_reissue 须为布尔值，且指定 weekly_end")
    if not isinstance(options["weekly_end"], str):
        raise ValueError("weekly_end 须为日期字符串")
    return parse_day(options["weekly_end"]), reissue


def _json(value):
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
    ).encode()


def _hash(value):
    return hashlib.sha256(_json(value)).hexdigest()


def _cutoff(day):
    return datetime.combine(day, time(12), BEIJING).astimezone(UTC)


def _entries(manifest):
    return {
        frozen_batch_path(entry): (run, entry)
        for run in (manifest or {}).get("runs", {}).values()
        for entry in run["forecasts"].values()
    }


def _new_model(version):
    return bool(re.fullmatch(r"t164-v[1-9][0-9]*", version or ""))


def _first_formal_goal(archive, entries, publications, at, end, *, t164=False):
    for path, (run, entry) in sorted(
        entries.items(), key=lambda item: instant(item[1][1]["generated_utc"])
    ):
        generated = instant(entry["generated_utc"])
        released = publications.get(path, {}).get("published_utc")
        if (
            generated < end
            and released
            and generated <= instant(released) <= at
            and frozen_formal_model(run).name == GOAL_PRICING
            and (not t164 or _new_model(frozen_formal_model(run).version))
            and load_frozen_batch(archive, entry)["mode"] == "prematch"
        ):
            return generated
    return None


def _sale_evidence(row, official_catalogue):
    if row["source"] != "jc" or row.get("jc_backup") or row.get("sfc_only"):
        return False
    if row.get("jc_num"):
        return True
    seen = official_catalogue.get(row["match_id"])
    return seen is not None and seen <= instant(row["generated_utc"])


def _eligible(rows, scores, results, catalogue, start, end, switched, at):
    earliest = min(start, switched) if switched is not None else start
    latest, ineligible = {}, {}
    for row in prematch_rows(rows, at):
        key = row["match_id"]
        result = results.get(key)
        kickoff = instant((result or row)["kickoff_utc"])
        if not earliest <= kickoff < end or row["source"] != "jc":
            continue
        reason = (
            "official_sale_unproven"
            if not _sale_evidence(row, catalogue)
            else result_reason(row, result, at)
        )
        if reason:
            ineligible[key] = reason
        else:
            latest[key] = row
    excluded = Counter(reason for key, reason in ineligible.items() if key not in latest)
    selected = []
    for row in sorted(latest.values(), key=lambda r: (instant(r["kickoff_utc"]), r["match_id"])):
        key = row["match_id"]
        result = results[key]
        saved = scores.get(record_key(key, row["batch_id"]))
        if not saved or not score_matches_forecast(saved, row):
            excluded["stored_score_missing"] += 1
        elif (
            any(saved[k] != result[k] for k in ("home_goals", "away_goals"))
            or instant(saved["available_utc"]) > at
        ):
            excluded["stored_result_conflict"] += 1
        else:
            selected.append((row, saved, result))
    return selected, dict(excluded)


def _attachments(archive, manifest, run, entry, row_cache):
    parent_path = frozen_batch_path(entry)
    if parent_path in row_cache:
        return row_cache[parent_path]
    goal_path = entry["goal_pricing_path"]
    goal_receipt = _validated_receipt(
        archive, entry, goal_path, "goal_pricing_", manifest["files"][goal_path]
    )
    old_path = entry.get("dixon_coles_path")
    old = None
    if not run.get("previous_model_version"):
        old, _reason = load_old_batch(
            archive, entry, run_id=run["run_id"], manifest=manifest, require_publication=True
        )
    old_rows, old_receipt, old_generated = {}, None, None
    if run.get("previous_model_version"):
        old_path = entry.get("goal_pricing_previous_path")
        if old_path:
            prior = json.loads(_path(archive, old_path).read_bytes())
            selected = (
                prior
                if run["previous_model_version"] == "t142-v1"
                else prior.get("absence_variant") or prior
            )
            old_receipt = _validated_receipt(
                archive, entry, old_path, "goal_pricing_previous_", manifest["files"][old_path]
            )
            if prior.get("status") == selected.get("status") == "complete":
                old_rows = {row["match_id"]: row for row in selected["predictions"]}
                old_generated = instant(prior["generated_utc"])
    elif old:
        old_receipt = _validated_receipt(
            archive, entry, old_path, "dixon_coles_", manifest["files"][old_path]
        )
        old_rows = {row["match_id"]: row for row in old["predictions"]}
        old_generated = instant(old["generated_utc"])
    goal = json.loads(_path(archive, goal_path).read_bytes())
    variant = goal.get("absence_variant") or {}
    with_absences = (
        {r["match_id"]: r for r in variant["predictions"]}
        if variant.get("status") == "complete"
        and variant.get("model_version")
        == (run.get("formal_model_version") if goal.get("schema_version") == 4 else "t148-v1")
        else {}
    )
    document = dict(
        goal_path=goal_path,
        goal_published=instant(goal_receipt["published_utc"]) if goal_receipt else None,
        no_absences={row["match_id"]: row for row in goal["predictions"]},
        absences=with_absences,
        old_path=old_path,
        old_rows=old_rows,
        old_generated=old_generated,
        old_published=instant(old_receipt["published_utc"]) if old_receipt else None,
    )
    row_cache[parent_path] = document
    return document


def _record(archive, manifest, entries, row, score, result, markets, quotes, cache, switched):
    key = row["match_id"]
    model, blind = archived_scores(score, markets.get(score["record_id"], {}), result)
    bucket = "formal" if row["model_name"] == GOAL_PRICING else "old_formal"
    if row.get("formal_fallback_reason"):
        bucket = "fallback"
    scores = {bucket: model, "blind": blind, "odds": odds_scores(quotes, result)}
    extra = {}
    evidence = {row["forecast_path"]: row["forecast_sha256"]}
    kickoff = instant(row["kickoff_utc"])
    if bucket == "formal":
        run, entry = entries[row["forecast_path"]]
        source = _attachments(archive, manifest, run, entry, cache)
        goal_path = source["goal_path"]
        evidence[goal_path] = manifest["files"][goal_path]
        goal_time = source["goal_published"]
        if goal_time is not None and goal_time < kickoff:
            for name, kind in (("absences", "with_absences"), ("no_absences", "without_absences")):
                prediction = source[name].get(key)
                if prediction and prediction["status"] == "predicted":
                    scores[kind] = probability_scores(prediction["probabilities"], result)
            if (
                _new_model(row["model_version"])
                and {"with_absences", "without_absences"} <= scores.keys()
            ):
                extra["strict_absences"] = strict_prediction(source["absences"][key])
        old_time = source["old_published"]
        if (
            old_time is not None
            and source["old_generated"] is not None
            and source["old_generated"] <= old_time < kickoff
        ):
            prior = source["old_rows"].get(key)
            if prior and "probabilities" in prior:
                half = prior.get("half_share")
                prior = dict(
                    prior,
                    half_full_time={"status": "experimental", "share": half["share"]}
                    if half
                    else {},
                )
            scores["shadow"] = shadow_scores(prior, result)
            if scores["shadow"]:
                evidence[source["old_path"]] = manifest["files"][source["old_path"]]
    return {
        **{
            name: row[name]
            for name in (
                "match_id",
                "batch_id",
                "generated_utc",
                "kickoff_utc",
                "published_utc",
                "model_name",
                "model_version",
                "league",
                "home",
                "away",
            )
        },
        **extra,
        "record_id": score["record_id"],
        "result": {
            name: result[name]
            for name in (
                "home_goals",
                "away_goals",
                "ht_home_goals",
                "ht_away_goals",
                "available_utc",
            )
        },
        "market_quotes_sha256": _hash(quotes) if quotes else None,
        "formal_group": bucket,
        "formal_fallback_reason": row.get("formal_fallback_reason"),
        "cumulative": switched is not None
        and instant(row["generated_utc"]) >= switched
        and kickoff >= switched,
        "files": evidence,
        "scores": scores,
    }


def _group(rows):
    return {
        "matches": len(rows),
        "match_list_sha256": _hash([(row["match_id"], row["batch_id"]) for row in rows]),
        "markets": summarize(rows),
    }


def _known_cards(root, day):
    variants = {}
    for path in root.glob(f"{day}*"):
        match = STEM.fullmatch(path.stem)
        if not match or match[1] != day.isoformat() or path.suffix not in (".json", ".md"):
            continue
        sequence = int(match[2] or 1)
        variants.setdefault(sequence, set()).add(path.suffix)
    if not variants:
        return 0, None
    max_sequence = max(variants)
    if set(variants) != set(range(1, max_sequence + 1)) or any(
        suffixes != {".json", ".md"} for suffixes in variants.values()
    ):
        raise ValueError("每周成绩单缺少成对归档或序号")
    key = f"{day}-{max_sequence}" if max_sequence > 1 else str(day)
    return max_sequence, _read_card(root, key)


def due(archive, now=None):
    """Return the newest Friday whose week is over and still has no card, else None."""
    now = instant(now or datetime.now(UTC))
    day = now.astimezone(BEIJING).date()
    day -= timedelta(days=(day.weekday() - 4) % 7)
    if now < _cutoff(day) + READY:
        day -= timedelta(days=7)
    return None if _known_cards(_path(Path(archive), DIRECTORY), day)[0] else day


def _read_card(root, stem):
    key = STEM.fullmatch(stem)
    if not key:
        raise ValueError("每周成绩单文件名无效")
    card = json.loads(_path(root, stem + ".json").read_bytes())
    if (
        not isinstance(card, dict)
        or card.get("schema_version") != 1
        or card.get("period_end_beijing") != key[1]
        or card.get("revision") != int(key[2] or 1)
        or card.get("markdown_sha256") != digest(_path(root, stem + ".md"))
    ):
        raise ValueError("每周成绩单清单或 Markdown 校验失败")
    return card


def digest_card(archive, path, today) -> str | None:
    """On Friday prefer today's verified job output, then today's latest archived edition."""
    if today.weekday() != 4:
        return None
    stem = Path(path).stem if path else ""
    key = STEM.fullmatch(stem)
    supplied_today = key and key[1] == today.isoformat() and path == f"{DIRECTORY}/{stem}.md"
    try:
        root = _path(Path(archive), DIRECTORY)
        if supplied_today:
            try:
                _read_card(root, stem)
            except (ValueError, OSError):
                # A later, valid reissue can still be available.
                pass
            else:
                return path
        revision, _ = _known_cards(root, today)
        if not revision and not supplied_today:
            return None
    except (ValueError, OSError):
        revision = 0
    if not revision:
        LOG.warning("每周成绩单待核对，日报略过其链接")
        return None
    stem = str(today) if revision == 1 else f"{today}-{revision}"
    return f"{DIRECTORY}/{stem}.md"


def _load(archive, day, revision, previous):
    names = ("feed_manifest.json", MANIFEST, "scoreboard/summary.json")
    frozen_inputs = {name: digest(archive / name) for name in names if (archive / name).is_file()}
    scored, _, summary, _raw = read_state(archive)
    if not summary:
        raise ValueError("缺少已发布的记分板，请先完成既有记分")
    scores = {
        row["record_id"]: row
        for row in scored
        if row.get("validation_status") != "experimental_unadopted"
    }
    if len(scores) != sum(
        row.get("validation_status") != "experimental_unadopted" for row in scored
    ):
        raise ValueError("已存正式评分含重复比赛/批次")
    market_rows, _raw = _read_markets(archive, summary)
    markets = {row["record_id"]: row for row in market_rows}
    at = instant(summary["as_of_utc"])
    end = _cutoff(day)
    start = _cutoff(day - timedelta(days=7))
    manifest = verify_forecasts(archive)
    publications = publication_times(archive, manifest)
    entries = _entries(manifest)
    switched = _first_formal_goal(archive, entries, publications, at, end)
    new_start = _first_formal_goal(archive, entries, publications, at, end, t164=True)
    forecasts = load_forecasts(archive, at, publications=publications)
    with TemporaryDirectory(prefix="zucai-weekly-") as temporary:
        database = Path(temporary) / "data/zucai.db"
        feed = restore_feeds(archive, database)
        catalogue = {}
        for row in audit_rows(archive, feed, "jc_catalog", at, all_shards=True) or ():
            if row.get("match_id") and row.get("jc_num") and row.get("sale_status") == "Selling/1":
                stamp = instant(row["captured_utc"])
                catalogue[row["match_id"]] = min(stamp, catalogue.get(row["match_id"], stamp))
        selected, excluded = _eligible(
            forecasts, scores, read_results(database), catalogue, start, end, switched, at
        )
        odds = read_odds(database, [row for row, _score, _result in selected])
    cache = {}
    records = [
        _record(
            archive,
            manifest,
            entries,
            row,
            score,
            result,
            markets,
            odds.get(row["match_id"], {}),
            cache,
            switched,
        )
        for row, score, result in selected
    ]
    period = _group([row for row in records if instant(row["kickoff_utc"]) >= start])
    cumulative = _group([row for row in records if row["cumulative"]])
    if any(digest(archive / name) != sha for name, sha in frozen_inputs.items()):
        raise ValueError("每周成绩单输入归档在计算期间变化")
    return {
        "schema_version": 1,
        "revision": revision,
        "period_end_beijing": day.isoformat(),
        "start_utc": start.isoformat(),
        "end_utc": end.isoformat(),
        "score_through_utc": at.isoformat(),
        "cumulative_start_utc": switched.isoformat() if switched is not None else None,
        "odds_rule": ODDS_RULE,
        "bootstrap": BOOTSTRAP,
        "bet_allowed": False,
        "score_files": {
            key: summary["files"][key]
            for key in ("scored.jsonl", "markets.jsonl")
            if key in summary["files"]
        },
        "frozen_files": dict(pair for row in records for pair in row["files"].items()),
        "match_list_sha256": _hash([(r["match_id"], r["batch_id"]) for r in records]),
        "matches": records,
        "excluded": excluded,
        "period": period,
        "cumulative": cumulative,
        **({"absence_impact": weekly_impact(records, new_start)} if new_start else {}),
        "previous": previous,
    }


def _write_pair(root, stem, markdown, document):
    md_path, json_path = (_path(root, stem + suffix) for suffix in (".md", ".json"))
    try:
        _atomic_write(md_path, markdown)
        _atomic_write(json_path, _json(document))
    except BaseException:
        md_path.unlink(missing_ok=True)
        json_path.unlink(missing_ok=True)
        raise
    return md_path


def _previous_card(root, day):
    dates = set()
    for path in root.glob("*.json"):
        match = STEM.fullmatch(path.stem)
        if match:
            date_from_path = parse_day(match[1])
            if date_from_path < day:
                dates.add(date_from_path)
    if not dates:
        return None
    previous_day = max(dates)
    revision, card = _known_cards(root, previous_day)
    stem = str(previous_day) if revision == 1 else f"{previous_day}-{revision}"
    return dict(
        path=f"{DIRECTORY}/{stem}.json",
        sha256=digest(_path(root, stem + ".json")),
        formal_odds={
            pool: card["period"]["markets"][pool]["comparisons"]["formal_odds"]["difference"]
            for pool in POOLS
        },
    )


def run(archive, period_end, *, reissue=False, now=None):
    archive = Path(archive).resolve()
    day = parse_day(period_end.isoformat() if isinstance(period_end, date) else period_end)
    today = instant(now or datetime.now(UTC)).astimezone(BEIJING).date()
    if day > today:
        raise ValueError("不能提前生成未来日期的每周成绩单")
    root = _path(archive, DIRECTORY)
    root.mkdir(parents=True, exist_ok=True)
    lock = _path(root, f".{day}.lock")
    lock.mkdir()
    try:
        current, _card = _known_cards(root, day)
        if current and not reissue:
            stem = str(day) if current == 1 else f"{day}-{current}"
            return _path(root, stem + ".md")
        evidence = _previous_card(root, day)
        revision = current + 1
        stem = str(day) if revision == 1 else f"{day}-{revision}"
        document = _load(archive, day, revision, evidence)
        markdown = render(document)
        document["markdown_sha256"] = hashlib.sha256(markdown).hexdigest()
        path = _write_pair(root, stem, markdown, document)
        LOG.info("每周成绩单已生成 %s", path)
        return path
    finally:
        lock.rmdir()
