import json, sys
from datetime import date
from pathlib import Path
from zucai.season_refresh import preview
from zucai.cloud_catalogue_backfill import catalogue_scopes, _catalogue
root = Path(sys.argv[1]); day = date.fromisoformat(sys.argv[2])
p = catalogue_scopes(root, "apif"); print("整季范围", len(p["scopes"]), "missing", p["missing"], "excluded", len(p["excluded"]), p["excluded"][:5], p["catalogue_path"])
v = preview(root, day)
print("今天要刷新", len(v["refresh"]), "跳过", len(v["skipped"]), "待重探名单", len(v["reprobe"]), v["reprobe"])
print("active", len(v["active"]))
tail = lambda s: int(s.split("/")[1])
print("2026/2027 不刷新的", {k: r for k, r in v["inactive"].items() if tail(k) >= 2026})
print(sorted(list(v["refresh"]) + list(v["skipped"])))
