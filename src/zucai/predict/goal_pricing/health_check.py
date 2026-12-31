"""Offline health check for the full T164 metric profile. No selection or publication."""

import argparse
import gc
import hashlib
import json
import logging
import re
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from zucai.absences import SIDES, validate_apif_document
from zucai.predict.base import utc
from zucai.predict.goal_pricing import (
    daily,
    health_archive,
    health_inputs,
    history,
    manual_lists,
    standings_check,
    t164_context,
    t164_daily,
)
from zucai.predict.goal_pricing.awarded_results import summary as awarded_summary
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, read_schedule_rounds
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.predict.goal_pricing.model import _ABSENCE_LIMIT, FULL_METRIC_PROFILE
from zucai.predict.goal_pricing.national_targets import route_national_target
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.replay import _read_session
from zucai.predict.goal_pricing.t164_model import Trial
from zucai.predict.goal_pricing.t164_players import PlayerHistory
from zucai.predict.goal_pricing.t263_on_pitch import PitchHistory
from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory
from zucai.predict.goal_pricing.version_parameters import read_version_parameters

LOG = logging.getLogger(__name__)
MARKET = re.compile(r"(?:^|_)(?:odds|market|price|prices|sp|bookmaker|ev)(?:_|$)", re.I)


class Reads:
    def __init__(self):
        self.columns = defaultdict(set)
        self.market = set()

    def authorize(self, action, table, column, *_):
        if action == sqlite3.SQLITE_READ and table and not table.startswith("sqlite_"):
            self.columns[table].add(column or "*")
            if MARKET.search(table) or MARKET.search(column or ""):
                self.market.add(f"{table}.{column or '*'}")
                return sqlite3.SQLITE_IGNORE
        return sqlite3.SQLITE_OK

    def attach(self, connection, _):
        if isinstance(connection, sqlite3.Connection):
            connection.set_authorizer(self.authorize)

    @contextmanager
    def observe(self):
        event.listen(Engine, "connect", self.attach)
        try:
            yield
        finally:
            event.remove(Engine, "connect", self.attach)


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _revision():
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, capture_output=True, text=True
    )
    return result.stdout.strip() if result.returncode == 0 else None


def _peak():
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("faults", wintypes.DWORD),
                ("peak", ctypes.c_size_t),
                ("remaining", ctypes.c_size_t * 7),
            ]

        memory = Counters()
        memory.cb = ctypes.sizeof(memory)
        if not ctypes.windll.psapi.GetProcessMemoryInfo(
            ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(memory), memory.cb
        ):
            raise ctypes.WinError()
        return memory.peak
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
        1 if sys.platform == "darwin" else 1024
    )


def _read_batch(directory):
    path = directory / "forecast.json"
    if (directory / "manifest.json").exists():
        manifest = json.loads((directory / "manifest.json").read_bytes())
        if _digest(path) != manifest["files"]["forecast.json"]:
            raise ValueError("冻结批次校验码不符")
    batch = json.loads(path.read_bytes())
    roster = directory / "absences.json"
    frozen = None
    if roster.exists():
        document = json.loads(roster.read_bytes())
        frozen = validate_apif_document(document, batch, directory.name, allow_at_cutoff=True)[
            "matches"
        ]
    # Project only identity and time. Archived prices and probabilities never reach the fold.
    return dict(
        batch_id=batch["batch_id"],
        as_of_utc=batch["as_of_utc"],
        predictions=[{"match_id": key} for key in sorted(daily._matches(batch))],
    ), frozen


def _fixtures(batch, corpus, rows, cutoff):
    fixtures = []
    excluded = {}
    model = SimpleNamespace(league_index={r["league"] for r in rows})
    for key in sorted(daily._matches(batch)):
        match, _ = route_national_target(corpus.fixture(key), corpus._fixtures)
        reason = daily._reason(match or {}, (match or {}).get("kickoff_utc"), cutoff, model)
        if reason:
            excluded[key] = reason
        else:
            fixtures.append(match)
    return fixtures, excluded


_FROZEN_GAPS = {"rows_restore_failed", "read_time_team_identity_missing"}
_COUNT_FIELDS = {
    path
    for side in SIDES
    for path in (f"absence.{side}.missing_n", f"personnel.{side}.absence_evidence.missing_n")
}


def _different(left, right, prefix=""):
    if isinstance(left, dict) and isinstance(right, dict):
        for key in sorted(left.keys() | right.keys(), key=str):
            path = f"{prefix}.{key}" if prefix else str(key)
            if key not in left or key not in right:
                yield path
            else:
                yield from _different(left[key], right[key], path)
    elif left != right:
        if prefix in _COUNT_FIELDS and left is not None and right is not None:
            if min(left, _ABSENCE_LIMIT) == min(right, _ABSENCE_LIMIT):
                return
        yield prefix


def _path_category(fields, daily_inputs, replay_inputs, frozen):
    # A missing receipt alone cannot explain a probability change. Require
    # actual roster differences and the frozen reason for each recovered side.
    affected = {
        side
        for side in SIDES
        if any(
            path.startswith((f"absence.{side}.", f"personnel.{side}.absence_players"))
            for path in fields
        )
    }
    if not affected or any(not path.startswith(("absence.", "personnel.")) for path in fields):
        return "other", {}
    reasons = {}
    for side in affected:
        reason = frozen.get(side, {}).get("reason_code")
        if (
            reason not in _FROZEN_GAPS
            or daily_inputs["absence"][side]["known"]
            or not replay_inputs["absence"][side]["known"]
        ):
            return "reader_difference", {}
        reasons[side] = reason
    return "frozen_incomplete", reasons


def _compare_paths(corpus, database, cutoff, config, batch, frozen, rounds, zones, trial):
    from zucai.predict.goal_pricing.t164_replay import Replay

    current = t164_context.prepare_fold(
        corpus,
        cutoff,
        parameters=config.parameters,
        schedule=t164_context.DailySchedule(
            corpus._fixtures, zones, rounds, cutoff=cutoff, full_profile=True
        ),
        zones=zones,
        database=database,
        metric_profile=FULL_METRIC_PROFILE,
    )
    _, predicted = t164_daily._rows(current, batch, trial, config.version, frozen, None)
    selected = [row for row in predicted if row["status"] == "predicted"]
    del current
    gc.collect()
    replay = Replay(
        corpus,
        database,
        MotivationSchedule(corpus._fixtures, zones, rounds, full_profile=True),
        zones,
        None,
        metric_profile=FULL_METRIC_PROFILE,
    )
    context = replay._new_fold(cutoff, config.parameters)
    fixtures = [
        route_national_target(corpus.fixture(r["match_id"]), corpus._fixtures)[0] for r in selected
    ]
    observed = context.fold.predict(trial, context.targets(fixtures)) if fixtures else []
    comparisons = []
    for daily_row, other in zip(selected, observed, strict=True):
        left, right = daily_row["probabilities"], other["probabilities"]
        differences = []
        for pool, values in left.items():
            if values is None and right[pool] is None:
                continue
            if values is None or right[pool] is None or values.keys() != right[pool].keys():
                raise ValueError("两条路径的玩法或档位不同")
            differences.extend(abs(value - right[pool][k]) for k, value in values.items())
        delta = max(differences)
        key = daily_row["match_id"]
        daily_inputs, replay_inputs = daily_row["t164_inputs"], other["t164_inputs"]
        # The model inputs already contain effective counts. Only the daily
        # attachment retains the raw number, even when probabilities agree.
        capped = {}
        for side in SIDES:
            count = daily_row["absences"][side]
            raw = count["missing_n"]
            if (
                raw is not None
                and raw > _ABSENCE_LIMIT
                and count["effective_missing_n"] == replay_inputs["absence"][side]["missing_n"]
            ):
                capped[side] = raw
        fields, category, reasons = [], None, {}
        if delta > 1e-9:
            fields = list(_different(daily_inputs, replay_inputs))
            category, reasons = _path_category(
                fields, daily_inputs, replay_inputs, (frozen or {}).get(key, {})
            )
        comparisons.append(
            dict(
                match_id=key,
                max_difference=delta,
                different_fields=fields,
                category=category,
                frozen_reasons=reasons,
                capped_counts=capped,
            )
        )
    categories = {name: 0 for name in ("reader_difference", "frozen_incomplete", "other")}
    for row in comparisons:
        if row["category"]:
            categories[row["category"]] += 1
    return dict(matches=comparisons, over_tolerance=sum(categories.values()), categories=categories)


@contextmanager
def _measure(times, name):
    start = perf_counter()
    yield
    times[name] = round(perf_counter() - start, 3)
    LOG.info("%s 完成 %.1f 秒，峰值 %.2f GB", name, times[name], _peak() / 1e9)


def _counts(targets):
    years = defaultdict(Counter)
    for row in targets:
        counts = years[str(row["year"])]
        counts["sides"] += 1
        counts["reference_only"] += int(row["reference_only"])
        counts["away_ground"] += int(row["away_ground"])
        if not row["absence"]["listed"]:
            counts["absence." + str(row["absence"]["reason"])] += 1
        for key, visible in dict(
            absence=row["absence"]["listed"],
            coach=row["coach"] != "unknown",
            form=not row["reference_only"],
            pregame=row["lineup"] is not None,
            players=row["players"],
            events=row["event_pages"] > 0,
            **{tier: row["technical_tiers"][tier] > 0 for tier in ("xg", "api", "fd")},
            standings=row["standings"] is not None,
            next_match=row["next_match"] is not None,
            neutral=row["neutral"],
            stats=row["windows"]["20"]["technical"] > 0,
        ).items():
            counts[key] += int(visible)
            if key != "neutral":
                counts[key + "_missing"] += int(not visible)
    return years


def _unverified(corpus):
    dropped = corpus._results.attrs.get("unverified_source_rows", ())
    leagues = Counter(corpus._fixtures[mid]["league"] for mid in dropped)
    return dict(total=len(dropped), by_league=leagues)


def table_inputs(database, *, with_absences):
    """Use the full model's history and round labels in both offline checks."""
    corpus = history.load_corpus(
        database, with_absences=with_absences, date_late=True, new_teams=True
    )
    venues = NeutralVenues.read()
    zones = read_league_zones()
    engine = _read_session(database)
    try:
        with Session(engine) as session:
            rounds = read_schedule_rounds(session)
    finally:
        engine.dispose()
    return corpus, venues, zones, rounds


def inspect_inputs(database, batch_dir, parameters, *, paths=False, standings=None):
    times = {}
    start = perf_counter()
    database = database.resolve(strict=True)
    with _measure(times, "metadata"):
        fingerprint = _digest(database)
        batch, frozen = _read_batch(batch_dir)
        cutoff = utc(batch["as_of_utc"])
        config = read_version_parameters(
            json.loads(parameters.read_bytes())["model_version"], path=parameters
        )
        trial = Trial(**config.trial)
    reads = Reads()
    with _measure(times, "archive"), closing(health_archive.open_database(database)) as db:
        db.set_authorizer(reads.authorize)
        linked_inputs = defaultdict(set)
        archive = health_archive.inventory(db, database, cutoff, linked_inputs)
        if standings:
            labels = standings_check.club_labels(db)
    with reads.observe():
        with _measure(times, "corpus"):
            corpus, venues, zones, rounds = table_inputs(database, with_absences=True)
            archive["teams"]["unverified"] = _unverified(corpus)
        with _measure(times, "history"):
            rows = t164_context.full_history(corpus, cutoff, neutral_venues=venues)
            fixtures, excluded = _fixtures(batch, corpus, rows, cutoff)
            duplicates = health_archive.duplicate_games(rows)
            schedule = MotivationSchedule(corpus._fixtures, zones, rounds, full_profile=True)
            prepared = t164_context.full_targets(
                corpus,
                cutoff,
                fixtures,
                history=rows,
                neutral_venues=venues,
                frozen_absences=frozen,
            )
        with _measure(times, "hand_lists"):
            # One census serves both the standings reads below and section 9.
            official = corpus.official_results(cutoff, rows)
            round_labels = schedule.rounds
            tables = manual_lists.TableCensus(official, zones, round_labels, cutoff=cutoff)
            hand_lists = manual_lists.inspect_hand_lists(
                rows, prepared, zones, round_labels, venues, cutoff, census=tables
            )
            if standings:
                compared = standings_check.compare_all(
                    standings_check.read_pages(standings),
                    tables,
                    *labels,
                    exceptions=standings_check.read_exceptions(),
                )
        census = health_inputs.Census(cutoff)
        with _measure(times, "training"):
            census.training(corpus, rows, schedule, tables, trial)
        with _measure(times, "targets"):
            form = TechnicalFormHistory(rows, corpus, metric_profile=FULL_METRIC_PROFILE)
            targets = health_inputs.target_rows(
                prepared, form, schedule, tables, trial, census.audit
            )
        size = len(rows)
        awarded = awarded_summary(corpus.awarded)
        del form, tables, schedule
        gc.collect()
        with _measure(times, "players"):
            players = PlayerHistory.read(database, full_metrics=True, date_late=True)
            census.player_inputs(players, rows, prepared, targets)
            turned = Counter(role for _, role in players.swapped_pages)
            added = health_inputs.added_inputs(PitchHistory(corpus, players), rows, cutoff)
        if not paths:
            del corpus
        training = census.summary(rows, linked_inputs, archive["years"])
        del players, rows, linked_inputs, prepared
        gc.collect()
        comparisons = None
        if paths:
            with _measure(times, "paths"):
                comparisons = _compare_paths(
                    corpus, database, cutoff, config, batch, frozen, rounds, zones, trial
                )
    times["total"] = round(perf_counter() - start, 3)
    return dict(
        schema_version=1,
        code_commit=_revision(),
        database_sha256=fingerprint,
        batch_id=batch["batch_id"],
        as_of_utc=cutoff.isoformat(),
        parameters_sha256=config.sha256,
        profile=FULL_METRIC_PROFILE,
        trial=config.trial,
        inventory=dict(
            tables={name: sorted(fields) for name, fields in reads.columns.items()},
            features=sorted({key for year in census.values.values() for key in year}),
        ),
        archive=archive,
        training_matches=size,
        training=training,
        features=census.features(),
        reconciliation=census.comparisons,
        red_lines=census.audit.summary(sorted(reads.market)),
        duplicates=duplicates,
        targets=targets,
        excluded=excluded,
        target_counts=_counts(targets),
        resources=dict(seconds=times, peak_bytes=_peak()),
        paths=comparisons,
        hand_lists=hand_lists,
        **({"official_standings": compared} if standings else {}),
        awarded_results=awarded,
        swapped_pages=dict(xi=turned["start"], players=turned["player_stats"]),
        added_inputs=added,
    )


def main(argv=None):
    from zucai.predict.goal_pricing.health_report import changes, render

    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("database", "batch", "parameters", "out"):
        parser.add_argument("--" + argument, type=Path)
    parser.add_argument("--paths", action="store_true")
    parser.add_argument("--standings", type=Path, nargs="+")
    parser.add_argument("--compare", type=Path, nargs=2)
    args = parser.parse_args(argv)
    if args.compare:
        if any((args.database, args.batch, args.parameters, args.paths, args.out, args.standings)):
            parser.error("--compare 只接受两个输出目录")
        sys.stdout.write(
            changes(*(json.loads((d / "health.json").read_bytes()) for d in args.compare))
        )
        return 0
    if not all((args.database, args.batch, args.parameters, args.out)):
        parser.error("请指定 --database、--batch、--parameters 和 --out")
    args.out.mkdir(exist_ok=True, parents=True)
    document = inspect_inputs(
        args.database, args.batch, args.parameters, paths=args.paths, standings=args.standings
    )
    data = json.dumps(document, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2)
    report = render(document)
    (args.out / "health.json").write_text(data + "\n", encoding="utf-8")
    (args.out / "health.md").write_text(report, encoding="utf-8")
    return int(bool(document["red_lines"]["violations"]))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
