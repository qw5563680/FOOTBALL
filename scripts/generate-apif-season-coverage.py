"""Crop an archived API-Football league catalogue, without any network access."""

import argparse
import json
from pathlib import Path

from zucai.league_registry import provider_entries
from zucai.stats_scope import CATALOGUE_PATH, crop_catalogue


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("history", type=Path, help="另一份目录原件，只取 history_only 的赛事")
    parser.add_argument("--output", type=Path, default=CATALOGUE_PATH)
    options = parser.parse_args()
    current, history = {}, {}
    for code, entry in provider_entries("apif").items():
        (history if entry.get("history_only") else current)[code] = entry
    result = crop_catalogue(options.archive.read_bytes(), current)
    extra = crop_catalogue(options.history.read_bytes(), history)
    result["history_source_sha256"] = extra["source_sha256"]
    for field in ("leagues", "season_windows"):
        result[field].update(extra[field])
    options.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
