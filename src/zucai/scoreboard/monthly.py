"""Rebuild a monthly account of published picks from the three existing ledgers."""

import hashlib
import json
import logging
from collections import defaultdict
from decimal import Decimal

from zucai import daily_picks
from zucai.forecast_archive import _path
from zucai.formal_model import DIXON_COLES
from zucai.scoreboard import monthly_render, monthly_sfc
from zucai.scoreboard.score import OUTCOMES, instant
from zucai.sources.sporttery import BEIJING

LOG = logging.getLogger(__name__)


def _read(archive, name, hashes):
    key = f"scoreboard/{name}.jsonl"
    raw = _path(archive, key).read_bytes()
    hashes[key] = hashlib.sha256(raw).hexdigest()
    return [json.loads(line) for line in raw.splitlines()]


def _matches(scored, forecasts):
    latest = {}
    for row in scored:
        if row.get("validation_status") == "experimental_unadopted":
            continue
        key = row["match_id"]
        if key not in latest or instant(row["generated_utc"]) > instant(
            latest[key]["generated_utc"]
        ):
            latest[key] = row
    names = {(r["match_id"], r["batch_id"]): (r.get("home"), r.get("away")) for r in forecasts}
    by_month = defaultdict(list)
    excluded = 0
    for key, row in latest.items():
        if not key.startswith("jc:"):
            excluded += 1
            continue
        kickoff = instant(row["kickoff_utc"]).astimezone(BEIJING)
        probs = row["model_probabilities"]
        best = max(OUTCOMES, key=probs.__getitem__)
        odds = (row.get("market") or {}).get("probabilities")
        favourite = max(OUTCOMES, key=odds.__getitem__) if odds else None
        home, away = names.get((key, row["batch_id"]), (None, None))
        by_month[kickoff.strftime("%Y-%m")].append(
            dict(
                row,
                kickoff=kickoff,
                home=home,
                away=away,
                choice=best,
                confidence=probs[best],
                hit=best == row["actual"],
                favourite=favourite,
                market_hit=favourite == row["actual"],
            )
        )
    for rows in by_month.values():
        rows.sort(key=lambda r: (r["kickoff"], r["match_id"]), reverse=True)
    return by_month, excluded


def _other_markets(rows, markets):
    data = {}
    for kind in monthly_render.POOLS:
        saved = [markets.get(r["record_id"], {}).get(kind) for r in rows]
        saved = [m for m in saved if m and m.get("model_hit") is not None]
        data[kind] = dict(
            count=len(saved),
            hits=sum(m["model_hit"] for m in saved),
            baseline=sum(m["baseline_hit"] for m in saved),
        )
        if kind == "score":
            data[kind]["top_five"] = sum(bool(m.get("top_five_hit")) for m in saved)
    return data


def _comparison(rows):
    priced = [r for r in rows if r["favourite"]]
    split = [r for r in priced if r["choice"] != r["favourite"]]
    ours = sum(r["hit"] for r in split)
    theirs = sum(r["market_hit"] for r in split)
    return dict(
        count=len(priced),
        hits=sum(r["hit"] for r in priced),
        market_hits=sum(r["market_hit"] for r in priced),
        disagree=len(split),
        ours=ours,
        theirs=theirs,
        neither=len(split) - ours - theirs,
    )


def _picks(ledger):
    if not ledger:
        return {}
    out = {}
    for kind in daily_picks.KINDS:
        items = [r for r in ledger if r["kind"] == kind]
        settled = [r["settlement"] for r in items if r["settlement"]]
        valid = [r for r in settled if r["status"] != "void"]
        voids = len(settled) - len(valid)
        out[kind] = dict(
            count=len(items),
            settled=len(valid),
            void=voids,
            wins=sum(r["status"] == "won" for r in valid),
            stake=100 * (len(items) - voids),
            returned=float(sum(Decimal(str(r["return_per_100"])) for r in valid)),
        )
    return out


def _tally(rows):
    return dict(count=len(rows), hits=sum(r["hit"] for r in rows))


def _month(rows, markets, ledger):
    models = defaultdict(list)
    leagues = defaultdict(list)
    bands = [[], [], []]
    for row in rows:
        name = row["model_name"]
        # Older Dixon-Coles model_version values are hashes of individual training files.
        version = None if name == DIXON_COLES else row["model_version"]
        models[name, version].append(row)
        leagues[row["league"]].append(row)
        p = row["confidence"]
        bands[0 if p >= 0.6 else 1 if p >= 0.5 else 2].append(row)
    return dict(
        **_tally(rows),
        baseline=sum(r["actual"] == "h" for r in rows),
        draws=sum(r["actual"] == "d" for r in rows),
        draw_picks=sum(r["choice"] == "d" for r in rows),
        draw_hits=sum(r["choice"] == "d" and r["hit"] for r in rows),
        models=[
            dict(name=name, versions=sorted({r["model_version"] for r in group}), **_tally(group))
            for (name, _), group in sorted(models.items())
        ],
        leagues=[
            dict(
                league=league,
                **_tally(group),
                priced=sum(bool(r["favourite"]) for r in group),
                market_hits=sum(r["market_hit"] for r in group),
            )
            for league, group in sorted(leagues.items(), key=lambda pair: (-len(pair[1]), pair[0]))
        ],
        market=_comparison(rows),
        markets=_other_markets(rows, markets),
        bands=[
            dict(**_tally(group), expected=round(sum(r["confidence"] for r in group), 1))
            for group in bands
        ],
        picks=_picks(ledger),
    )


def build(archive, forecasts, at):
    hashes = {}
    matches, excluded = _matches(_read(archive, "scored", hashes), forecasts)
    markets = {r["record_id"]: r for r in _read(archive, "markets", hashes)}
    picks = defaultdict(list)
    for row in _read(archive, "daily_picks", hashes):
        if row["kind"] in daily_picks.KINDS:
            picks[row["sale_day"][:7]].append(row)
    issues, draw_hashes = monthly_sfc.collect(archive)
    months = {}
    current_month = instant(at).astimezone(BEIJING).strftime("%Y-%m")
    for month in sorted(set(matches) | set(picks) | set(issues or {}), reverse=True):
        if month > current_month:
            continue
        record = _month(matches[month], markets, picks[month])
        if issues is not None:
            record["sfc"] = monthly_sfc.summarize(issues.get(month, []))
        months[month] = record
    return dict(
        schema_version=1,
        as_of_utc=instant(at).isoformat(),
        bet_allowed=False,
        sha256=hashes | draw_hashes,
        excluded_non_jc=excluded,
        months=months,
    ), matches


def update(archive, forecasts, at, *, current_version=None):
    """Keep the prior report intact on any read, render or publication failure."""
    try:
        doc, matches = build(archive, forecasts, at)
        pages = _path(archive, "scoreboard/monthly")
        files = {
            _path(archive, f"scoreboard/monthly/{month}.md"): monthly_render.detail(
                month, data, matches[month], at, current_version=current_version
            ).encode()
            for month, data in doc["months"].items()
        }
        files[_path(archive, "scoreboard/monthly.md")] = monthly_render.index(doc).encode()
        text = json.dumps(doc, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2)
        files[_path(archive, "scoreboard/monthly.json")] = (text + "\n").encode()
        pages.mkdir(exist_ok=True)
        daily_picks._write(archive, files)
    except Exception:
        LOG.exception("每月战绩没写成，保留上一次的文件")
