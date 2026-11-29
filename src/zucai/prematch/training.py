"""Pair frozen, genuinely pre-match model grids with subsequently observed 90-minute labels."""

import json
from collections import Counter

from zucai.cloud_feeds import digest
from zucai.forecast_archive import _path
from zucai.forecast_publication import publication_times
from zucai.prematch.inputs import assemble, model_inputs
from zucai.prematch.schema import (
    SCOPE_VERSION,
    encoded,
    fixture,
    league_scope,
    physical,
    sha,
    stamp,
)
from zucai.report.render import load_batch
from zucai.sources.apif_stats import instant


def archived_forecasts(directory, cutoff, leagues):
    if directory is None:
        return
    manifest = json.loads((directory / "forecast_manifest.json").read_text(encoding="utf-8"))
    published = publication_times(directory, manifest, require_legacy_history=False)
    for run in manifest["runs"].values():
        for entry in run["forecasts"].values():
            if instant(entry["generated_utc"]) >= cutoff:
                continue
            name = entry["path"] + "/forecast.json"
            when = published.get(name, {}).get("published_utc")
            if when is None or instant(when) >= cutoff:
                continue
            path = _path(directory, name)
            if digest(path) != manifest["files"][name]:
                raise ValueError(f"训练用冻结预测哈希不符：{name}")
            batch = load_batch(path, allow_unknown_odds_time=True)
            at = instant(batch["as_of_utc"])
            if (
                batch["mode"] != "prematch"
                or batch["batch_id"] != entry["batch_id"]
                or not at <= instant(batch["generated_utc"]) <= instant(when)
            ):
                continue
            for row in batch["predictions"]:
                if (
                    row.get("league") in leagues
                    and row["status"] == "predicted"
                    and row["model_name"] == "dixon-coles"
                    and instant(when) < instant(row["kickoff_utc"])
                ):
                    yield {
                        "target": fixture(row),
                        "at": stamp(at),
                        "grid": row["score_matrix"],
                        "definition": row.get("model_definition_id"),
                        "source": name,
                        "source_sha256": manifest["files"][name],
                    }


def observations(cache):
    with cache.db:
        cache.db.execute("""CREATE TABLE IF NOT EXISTS observations (
            id TEXT PRIMARY KEY, at TEXT NOT NULL, body TEXT NOT NULL)""")


def remember(cache, sample):
    with cache.db:
        cache.db.execute(
            "INSERT OR IGNORE INTO observations VALUES (?,?,?)",
            (sha(sample), sample["at"], encoded(sample).decode()),
        )


def learning_rows(history, collector, directory, cutoff, leagues):
    leagues = {league for league in leagues if league_scope(league) is not None}
    if not leagues:
        return [], {}
    selected = {}
    rejected = Counter()

    def consider(row, *, cached=False):
        target = row["target"]
        match = history.matches.get(target["match_id"])
        result = history.results.get(target["match_id"])
        if (
            not match
            or not result
            or physical(target) != physical(match)
            or match["league"] not in leagues
            or not instant(row["at"])
            < instant(match["kickoff_utc"])
            < instant(result["available_utc"])
            < cutoff
        ):
            return
        # Older stored inputs can contain matches from other competitions. Keep
        # them on disk, but only reassemble published base grids or reuse scoped inputs.
        if cached and row.get("scope_version") != SCOPE_VERSION:
            rejected["unverified_observation_scope"] += 1
            return
        group = physical(match)
        if history.kickoff_conflict(group, cutoff):
            rejected["ambiguous_kickoff"] += 1
            return
        known_scores = {
            (r["home_goals"], r["away_goals"])
            for item in history.groups[group]
            if (r := history.results.get(item["match_id"])) and instant(r["available_utc"]) < cutoff
        }
        if len(known_scores) != 1:
            rejected["result_conflict"] += 1
            return
        h, a = next(iter(known_scores))
        grid = row["grid"]
        if max(h, a) >= len(grid) or not grid[h][a] > 0:
            rejected["outside_base_score_grid"] += 1
            return
        key = group
        # The newest admissible snapshot is selected independent of its outcome/features.
        rank = (instant(row["at"]), "pair" in row, row["source"])
        if key not in selected or rank > selected[key][0]:
            selected[key] = (rank, row, [h, a])

    for row in archived_forecasts(directory, cutoff, leagues):
        consider(row)
    for (blob,) in collector.cache.db.execute(
        "SELECT body FROM observations WHERE at<? ORDER BY at,id", (stamp(cutoff),)
    ):
        consider(json.loads(blob), cached=True)
    history.prefetch(
        game
        for _, row, _ in selected.values()
        if "pair" not in row
        for side in ("home", "away")
        for game in history.recent(
            row["target"][side], instant(row["at"]), league=row["target"]["league"]
        )
    )
    samples = []
    for _, row, goals in sorted(selected.values(), key=lambda r: (r[0], physical(r[1]["target"]))):
        match = history.matches[row["target"]["match_id"]]
        if "pair" in row:
            pair, fingerprint = row["pair"], row["input_sha256"]
        else:
            packet = assemble(history, collector, match, instant(row["at"]))
            pair, fingerprint = model_inputs(packet), sha(packet)
        samples.append(
            dict(
                match_id=match["match_id"],
                league=match["league"],
                definition=row["definition"],
                at=row["at"],
                available_utc=history.results[match["match_id"]]["available_utc"],
                kickoff_utc=match["kickoff_utc"],
                scope_version=SCOPE_VERSION,
                grid=row["grid"],
                pair=pair,
                goals=goals,
                input_sha256=fingerprint,
                source=row["source"],
                source_sha256=row["source_sha256"],
            )
        )
    return samples, dict(rejected)
