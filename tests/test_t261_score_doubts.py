"""T261-2. Exercise actual imports and the digest using synthetic T10/T14 captures."""

import csv
import hashlib
import json
import shutil
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest
import responses

from test_cloud_apis import CLOCK, FIXTURES, mock_apis, run_apis
from test_cloud_apis import environment as environment
from zucai.cloud_feeds import archive_info, restore_feeds
from zucai.daily_digest import _anomaly_sections
from zucai.sources.api_football import API
from zucai.sources.apif_command import fetch_apif
from zucai.sources.base import RawStore

SAMPLE = FIXTURES.parent / "t10"
AUDIT = "state/audit/apif_score_doubts.csv"


def pair(score):
    return dict(zip(("home", "away"), score, strict=True))


def replay(root, status, full, total, extra, *, label="Final", season=False):
    doc = json.loads((SAMPLE / "synthetic_season.json").read_bytes())
    game = doc["response"][3]
    game["fixture"]["status"]["short"] = status
    game["league"]["round"] = label
    game["goals"] = pair(total)
    game["score"].update(fulltime=pair(full), halftime=pair((0, 0)), extratime=pair(extra))
    day = "2024-09-16"
    doc.update(
        results=1, response=[game], parameters=doc["parameters"] if season else {"date": day}
    )
    scope = (
        dict(league_id=98, seasons=[2024], assume=timedelta(hours=3)) if season else dict(date=day)
    )
    raw = json.dumps(doc).encode()
    file = RawStore(root / "raw").save(
        "api-football",
        "fixtures",
        raw,
        "json",
        captured_at=datetime(2026, 11, 1, tzinfo=UTC),
        url=f"{API}/fixtures?" + ("league=98&season=2024" if season else f"date={day}"),
        status_code=200,
    )
    result = fetch_apif(
        **scope,
        raw_file=file,
        db=root / "db",
        aliases_path=SAMPLE / "synthetic_aliases.json",
        audit_dir=root / "state/audit",
        quota_path=root / "quota.json",
    )
    assert result["requests"] == result["rejected_rows"] == 0
    with sqlite3.connect(root / "db") as con:
        assert con.execute("SELECT home_goals,away_goals FROM results").fetchall() == [full]
    return result, hashlib.sha256(raw).hexdigest()


@pytest.mark.parametrize(
    "state,full,total,extra,reason",
    [
        ("FT", (1, 2), (3, 1), (None, None), "fulltime_exceeds_goals"),
        ("AET", (2, 1), (1, 3), (0, 1), "fulltime_exceeds_goals"),
        ("AET", (2, 1), (2, 1), (1, 0), "aet_same_score"),
        ("AET", (1, 1), (1, 1), (0, 0), "aet_same_score"),
        ("FT", (1, 0), (1, 0), (0, 1), "ft_extra_goals"),
        ("PEN", (1, 1), (1, 1), (1, 1), None),
        ("AET", (0, 0), (0, 0), (0, 0), None),
        ("AET", (0, 0), (1, 0), (1, 0), None),
        ("FT", (1, 0), (1, 0), (None, None), None),
        ("FT", (1, 0), (1, 0), (0, 0), None),
        ("FT", (1, 0), (1, 1), (0, 1), None),
        ("FT", (1, 0), (None, None), (1, 0), None),
        ("FT", (1, 0), (1, 0), (True, "2"), None),
    ],
)
def test_scores_are_audited_without_changing_import(tmp_path, state, full, total, extra, reason):
    result, sha = replay(tmp_path, state, full, total, extra)
    assert result["inserted"] == 1
    path = tmp_path / AUDIT
    if not reason:
        assert not path.exists()
        return
    with path.open(newline="") as stream:
        [row] = csv.DictReader(stream)
    assert row == dict(
        raw_sha256=sha,
        provider_match_id="9904",
        status=state,
        round_label="Final",
        fulltime="{}:{}".format(*full),
        goals="{}:{}".format(*total),
        extratime="" if extra[0] is None else "{}:{}".format(*extra),
        reason=reason,
    )


def test_same_observation_survives_replay_and_another_capture(tmp_path):
    scores = ("AET", (1, 1), (1, 1), (0, 0))
    first, sha = replay(tmp_path, *scores, season=True)
    assert first["score_doubt_ids"] == [9904]
    path = tmp_path / AUDIT
    original = path.read_bytes()
    again, _ = replay(tmp_path, *scores, season=True)
    changed, other = replay(tmp_path, *scores, label="New label")
    assert sha != other and not again.get("score_doubt_ids") and not changed.get("score_doubt_ids")
    assert path.read_bytes() == original
    replay(tmp_path, "AET", (1, 1), (1, 1), (1, 0))
    replay(tmp_path, "FT", (1, 1), (1, 1), (1, 0))
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [r["reason"] for r in rows] == ["aet_same_score", "aet_same_score", "ft_extra_goals"]
    assert rows[0]["raw_sha256"] == sha


def digest_lines(feed, run_id, at=CLOCK):
    return _anomaly_sections(feed, {}, {}, "example/repo", run_id=run_id, at=at)


def test_only_this_runs_new_games_appear_on_the_apif_line(environment, tmp_path, monkeypatch):
    def collect(name):
        with responses.RequestsMock() as api:
            mock_apis(api, apif_days=0)
            for offset in range(3):
                day = (CLOCK - timedelta(days=offset)).date()
                when = datetime.combine(day, datetime.min.time(), tzinfo=UTC)
                doc = json.loads((FIXTURES / "apif.json").read_bytes())
                doc["parameters"]["date"] = day.isoformat()
                game = doc["response"][0]
                game["fixture"].update(
                    id=9901 + offset, timestamp=int(when.timestamp()), date=when.isoformat()
                )
                if offset != 1:
                    game["goals"] = game["score"]["fulltime"]
                api.get(f"{API}/fixtures?date={day}", json=doc)
            run_apis(tmp_path, monkeypatch, environment, name)
        return archive_info(environment)

    old = tmp_path / "old"
    shutil.copytree(environment, old)
    first = collect("first")
    report = first["collection"]["apif"]
    assert report["score_doubts"] == 2 and report["status"] == "complete"
    assert report["rejected_rows"] == 0
    original = (environment / AUDIT).read_bytes()
    assert first["files"][AUDIT] == hashlib.sha256(original).hexdigest()
    [notice] = [line for line in digest_lines(first, "first") if "比分对不上" in line]
    assert notice.startswith("- apif：") and "比分对不上 2 场，待核" in notice
    assert "比分对不上" not in "".join(digest_lines(first, "second"))
    assert "比分对不上" not in "".join(digest_lines(first, "first", CLOCK - timedelta(seconds=1)))
    second = collect("second")
    assert not second["collection"]["apif"].get("score_doubts")
    assert "比分对不上" not in "".join(digest_lines(second, "second"))
    assert (environment / AUDIT).read_bytes() == original
    restored = tmp_path / "restore/zucai.db"
    restore_feeds(environment, restored)
    assert (restored.parent / AUDIT).read_bytes() == original
    restore_feeds(old, restored)
    assert not (restored.parent / AUDIT).exists()
