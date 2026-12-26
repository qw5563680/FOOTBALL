"""拿主干自己的 season_plan 读一份目录。搭一个只有 latest.json 和目录原件的小目录（临时目录，跑完就没了）。只读、断网。
用法 run_season_plan.py <apif-raw.json> <运行号>"""
import json, sys, tempfile, collections
from hashlib import sha256
from pathlib import Path
from zucai.cloud_season_pages_probe import season_plan
raw = Path(sys.argv[1]).read_bytes(); run = sys.argv[2]
with tempfile.TemporaryDirectory() as d:
    root = Path(d); folder = root / "state/catalogue" / run; folder.mkdir(parents=True)
    (folder / "apif-raw.json").write_bytes(raw)
    pointer = {"version": 1, "providers": {"apif": {"path": f"state/catalogue/{run}/apif.json", "raw_sha256": sha256(raw).hexdigest(), "run_id": run}}}
    (root / "state/catalogue/latest.json").write_text(json.dumps(pointer), encoding="utf-8")
    files = {"state/catalogue/latest.json": "", f"state/catalogue/{run}/apif-raw.json": ""}
    try:
        plan = season_plan(root, files)
    except ValueError as exc:
        print("season_plan 报错：ValueError:", exc); sys.exit(0)
    rows = plan["leagues"]
    print("赛事", len(rows), "|", dict(collections.Counter(r["skip_reason"] or "要问" for r in rows)),
          "| 要问的年份", dict(sorted(collections.Counter(r["season"] for r in rows if not r["skip_reason"]).items())),
          "| 种类", dict(collections.Counter(r["type"] for r in rows if not r["skip_reason"])))
