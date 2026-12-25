"""在数据分支目录那一小块的副本上，把「读到一份新目录 → 存下来 → 换指针」走一遍（断网，回答是造的）。
用法：store_real.py <试改副本根> <数据分支副本根> <造的目录 json> <临时目录>"""
import json
import os
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, sys.argv[1] + "/src")
os.environ["API_FOOTBALL_KEY"] = "offline-placeholder"
import responses  # noqa: E402
from zucai import stats_scope as S  # noqa: E402
from zucai.cloud_catalogue import _previous_pointers  # noqa: E402
from zucai.cloud_catalogue_backfill import catalogue_scopes  # noqa: E402
from zucai.league_registry import load_registry, provider_config  # noqa: E402
from zucai.season_refresh import (  # noqa: E402
    _read_directory, _store_directory, directory_due, directory_read, preview, progress,
)
from zucai.sources.api_football import ApiFootball  # noqa: E402
from zucai.sources.base import RawStore  # noqa: E402

arc, synth = Path(sys.argv[2]), Path(sys.argv[3])
root = Path(tempfile.mkdtemp(dir=sys.argv[4]))
(root / "state/audit").mkdir(parents=True)
shutil.copytree(arc / "state/catalogue/43562856462-1", root / "state/catalogue/43562856462-1")
shutil.copytree(arc / "state/catalogue/43539439430-1", root / "state/catalogue/43539439430-1")
for name in ("state/catalogue/latest.json", "state/audit/apif_season_refresh.csv", "state/api_football_quota.json"):
    shutil.copy(arc / name, root / name)
print("另一份存着的目录 43539439430-1 和 11-14 那份是不是同一份回答：",
      (arc / "state/catalogue/43539439430-1/apif-raw.json").read_bytes() == (arc / "state/catalogue/43562856462-1/apif-raw.json").read_bytes())
registry = load_registry()
now = lambda: datetime(2026, 12, 23, 2, 40, tzinfo=UTC)  # noqa: E731
day = now().date()
rows = progress(root)
print("进度表", len(rows), "行；上次读目录", directory_read(root, rows), "；今天该不该读", directory_due(root, rows, day))
before = _previous_pointers(root)
print("换以前指针复核：", sorted(before[0]), before[1])
report = dict(run_id="t2182-real", day=day.isoformat(), errors=[])
with tempfile.TemporaryDirectory() as temp, responses.RequestsMock() as http:
    http.get("https://v3.football.api-sports.io/leagues", body=synth.read_bytes(),
             headers={"X-RateLimit-Requests-Limit": "7500", "X-RateLimit-Requests-Remaining": "7498"})
    source = ApiFootball(store=RawStore(temp), leagues=provider_config("apif"),
                         quota_path=root / "state/api_football_quota.json",
                         reserve=registry["download_policy"]["daily_reserve"])
    path = _read_directory(root, source, registry, rows, report, now)
    print("读目录：请求", source.request_count, "次；结果", report.get("directory"), "；报错", report["errors"])
    folder = root / "state/catalogue/t2182-real"
    folder.mkdir()
    _store_directory(root, folder, source, "t2182-real", path)
print("新存的文件：", sorted((p.name, p.stat().st_size) for p in folder.iterdir()))
after = _previous_pointers(root)
print("换以后指针复核：", sorted(after[0]), after[1], "；接口那一项指向", after[0]["apif"]["run_id"],
      "；另两项没动", all(after[0][k] == before[0][k] for k in ("fd", "fdorg")))
row = rows["leagues"]
print("进度表里目录那一行：", {k: row[k] for k in ("outcome", "attempts", "raw_path", "day", "last_date")})
t, base = S.season_table(root), S._catalogue(S.CATALOGUE_PATH)
print("欧冠 2026 窗口", t["season_windows"]["2"]["2026"], "；德国杯（改名，用上一份）", t["season_windows"]["81"]["2026"],
      "；停住", S.directory_held(root))
plan = catalogue_scopes(root, "apif", registry=registry)
print("照存好的新目录排整季范围：", len(plan["scopes"]), "个；缺", [(m["code"], m["reason"][:10]) for m in plan["missing"]])
print("同一天再问该不该读：", directory_due(root, rows, day))
# 另外两处也读这个指针：竞彩目录那一步、整季页探测。看它们认不认新存的这一项。
from zucai import cloud_jc_catalogue as J  # noqa: E402
from zucai import cloud_season_pages_probe as P  # noqa: E402

print("竞彩目录那一步读指针：", sorted(J._previous_pointers(root)))
files = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
plan = P.season_plan(root, files)
print("整季页探测读目录：用的原件", plan["catalogue"], "；列出", len(plan["leagues"]), "项赛事")
