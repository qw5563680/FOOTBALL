"""Crop an archived API-Football league catalogue, without any network access."""

import argparse
import json
from pathlib import Path

from zucai.league_registry import provider_entries
from zucai.stats_scope import CATALOGUE_PATH, crop_catalogue


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", type=Path, default=CATALOGUE_PATH)
    options = parser.parse_args()
    result = crop_catalogue(options.archive.read_bytes(), provider_entries("apif"))
    options.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
