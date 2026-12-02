import json
from datetime import UTC, date, datetime

from zucai.cloud_feeds import export_feeds
from zucai.daily_digest import generate
from zucai.db import get_engine, init_db


def test_digest_reports_skipped_bridge_match_nums(tmp_path):
    database = tmp_path / "matches.sqlite3"
    engine = get_engine(database)
    try:
        init_db(engine)
    finally:
        engine.dispose()
    archive = tmp_path / "archive"
    now = datetime(2026, 12, 2, 18, tzinfo=UTC)
    day = date(2026, 12, 3)
    collected = dict(status="complete", errors=[], observed_utc="2026-12-02T17:56:15Z")

    export_feeds(database, archive, day, "offline", collection={"sfc": collected})
    manifest_path = archive / "feed_manifest.json"
    manifest = json.loads(manifest_path.read_bytes())

    def render(variant, **fields):
        manifest["collection"]["sfc"] = {**collected, **fields}
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        return generate(archive, tmp_path / variant, now=now, run_id="offline").read_bytes()

    previous = render("legacy")
    assert render("empty", bridge_skipped_match_nums=[]) == previous
    assert (
        render(
            "future",
            observed_utc="2026-12-02T18:00:01Z",
            bridge_skipped_match_nums=["周四003"],
        )
        == previous
    )
    actual = render("skipped", bridge_skipped_match_nums=["周四003"]).decode("utf-8")
    line = "对照页有 1 场没有编号，已跳过：周四003"
    section = actual.split("## 14 场胜负彩", 1)[1].split("\n## ", 1)[0]
    assert actual.count(line) == 1 and line in section.splitlines()
    assert actual.replace(f"{line}\n\n", "").encode("utf-8") == previous
    print(line)
