"""Report the first kickoff worth watching, without requiring an API match."""

import argparse
import csv
import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from zucai.pregame_schedule import _catalog, _current_issue, _rows, sale_ids
from zucai.sources.apif_stats import instant


def next_kickoff(archive, now, hours):
    feed = json.loads((archive / "feed_manifest.json").read_bytes())
    wanted = sale_ids(_catalog(archive, feed), now)
    wanted.update(_current_issue(archive, feed, now))
    end = now + timedelta(hours=hours)
    earliest = None
    for row in _rows(archive, feed, "state/matches.jsonl", feed["columns"]["matches"]):
        if row["match_id"] in wanted:
            kickoff = instant(row["kickoff_utc"])
            if now < kickoff <= end and (earliest is None or kickoff < earliest):
                earliest = kickoff
    return earliest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--hours", type=int, default=8)
    args = parser.parse_args(argv)
    if args.hours <= 0:
        parser.error("--hours 必须大于 0")
    try:
        first = next_kickoff(args.archive, datetime.now(UTC), args.hours)
    except (OSError, KeyError, ValueError, TypeError, IndexError, csv.Error) as exc:
        logging.getLogger(__name__).error("无法核对接下来的比赛：%s", exc)
        return 2
    if first is not None:
        print(first.isoformat())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
