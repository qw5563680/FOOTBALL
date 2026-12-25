"""开赛事的闸（identity-evidence，T68）读赛季窗口那一步：存了第二份目录以后，主干和试改版各是什么结果。
断网；第二份目录是造的。用法：gate_windows.py <程序根> <数据分支副本根> <造的目录 json> <临时目录>"""
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, sys.argv[1] + "/src")
from zucai.identity_gate_inventory import current_scope, season_windows  # noqa: E402
from zucai.league_registry import load_registry  # noqa: E402

arc, synth = Path(sys.argv[2]), Path(sys.argv[3])
root = Path(tempfile.mkdtemp(dir=sys.argv[4]))
files = {}


def put(rel, data):
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    files[rel] = hashlib.sha256(data).hexdigest()


for run in ("43539439430-1", "43562856462-1"):
    for name in ("apif-raw.json", "apif-meta.json"):
        put(f"state/catalogue/{run}/{name}", (arc / f"state/catalogue/{run}/{name}").read_bytes())
registry = load_registry()
configs = {c: e["config"] for c, e in registry["providers"]["apif"].items()
           if e["status"] == "verified" and e.get("mode") == "import"}


def run(label, cutoff):
    (root / "feed_manifest.json").write_text(json.dumps(dict(files=files)))
    try:
        windows = season_windows(root, cutoff)
    except ValueError as error:
        print(label, "→ 报错：", error)
        return
    facts = dict(configs=configs, season_windows=windows, matches=[])
    scopes = {c: current_scope(facts, c) for c in configs}
    have = sorted(c for c in configs if configs[c].get("current_season"))
    bad = sorted(c for c in have if not scopes[c]["verified"])
    print(label, "→ 读到", len(windows), "项赛事；写了本季年份的", len(have), "项里，本季窗口「核不实」的", len(bad), "项",
          [(c, configs[c]["league"], sorted({(w["start"], w["end"]) for w in scopes[c]["evidence"]})) for c in bad])


run("只有 11-14 那两份（一样的回答），截点 12-23", "2026-12-23T02:40:00+00:00")
raw = synth.read_bytes()
meta = json.loads((arc / "state/catalogue/43562856462-1/apif-meta.json").read_bytes())
meta.update(fetched_at_utc="2026-12-23T03:00:00.000000Z", sha256=hashlib.sha256(raw).hexdigest())
put("state/catalogue/new-one/apif-raw.json", raw)
put("state/catalogue/new-one/apif-meta.json", json.dumps(meta).encode())
run("加一份 12-23 03:00 读的新目录，截点 12-23 02:40（比新目录早）", "2026-12-23T02:40:00+00:00")
run("加一份 12-23 03:00 读的新目录，截点 12-24 02:40（比新目录晚）", "2026-12-24T02:40:00+00:00")
shutil.rmtree(root)
