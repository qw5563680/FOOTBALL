"""把两班探测存下的整季页（第 589 班 889 页、第 625 班 670 页）装进一份库的副本，断网跑。
走的是真补那一步的同一个入口 cloud_api_backfill.collect_planned_api_backfill，只把「问接口」换成「读存着的原件」。
用法：PYTHONPATH=<装好两份名单的仓库副本>/src python -B load_pages.py <库的副本.db> <赛事编号,…|全部> <页包.zip> [<页包.zip> …]
库的副本旁边要有 state/catalogue/latest.json 和它指的那份目录（还原出来就有）。同一季两个包里都有的，用后取的那一页。
真补分两班，每班的赛事名单由 scripts/generate-t197-domestic-leagues.py 打印；要照真的先后就分两次跑。"""
import collections, hashlib, json, pathlib, sys, time, zipfile
from urllib.parse import parse_qs, urlsplit

from zucai.cloud_api_backfill import collect_planned_api_backfill
from zucai.cloud_catalogue_backfill import catalogue_scopes
from zucai.league_registry import load_registry, provider_config
from zucai.sources.api_football import ApiFootball
from zucai.sources.base import RawStore

database, codes, packs = pathlib.Path(sys.argv[1]).resolve(), sys.argv[2], sys.argv[3:]
registry, root, run = load_registry(), database.parent, "trial-" + time.strftime("%H%M%S")
new = {k for k, v in registry["providers"]["apif"].items() if v.get("history_only")}
wanted = ",".join(sorted(new, key=int)) if codes == "全部" else codes
assert set(wanted.split(",")) <= new, "只装 history_only 的赛事"

pages = {}
for pack in packs:
    box = zipfile.ZipFile(pack)
    for name in box.namelist():
        if not name.endswith(".meta.json"):
            continue
        meta = json.loads(box.read(name))
        url = urlsplit(meta["url"])
        query = parse_qs(url.query)
        if not url.path.endswith("/fixtures") or set(query) != {"league", "season"}:
            continue
        key = query["league"][0], int(query["season"][0])
        if key not in pages or pages[key][2]["fetched_at_utc"] < meta["fetched_at_utc"]:
            pages[key] = box, name.removesuffix(".meta.json"), meta


class Stored(ApiFootball):
    """接口的位置上换成存着的原件；没有的季照「没取到」报，不会去联网。"""

    def _request(self, *args, **kwargs):
        raise RuntimeError("副本上不许问接口")

    _send = _request

    def fetch_raw(self, *, league_id, season):
        box, name, meta = pages[str(league_id), season]
        body = box.read(name)
        assert hashlib.sha256(body).hexdigest() == meta["sha256"], name
        path = self.store.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        path.with_suffix(path.suffix + ".meta.json").write_text(json.dumps(meta), encoding="utf-8")
        return path


plan = catalogue_scopes(root, "apif", wanted, 2023, 2027, registry=registry)
lost = [(c, s["season"]) for c, s in plan["scopes"] if (c, s["season"]) not in pages]
print("要装的季", len(plan["scopes"]), "；两个包里没有的", lost, "；目录说没有或有冲突的", len(plan["missing"]), len(plan["excluded"]), flush=True)
raw = root / "state/catalogue" / run / "backfill"
source = Stored(store=RawStore(raw), leagues=provider_config("apif"), quota_path=root / "state/api_football_quota.json")
began = time.time()
report = collect_planned_api_backfill(database, run, provider="apif", scopes=[(c, s) for c, s in plan["scopes"] if (c, s["season"]) in pages], source=source, raw_root=raw, status_probe=False)
print("用时 %.0f 秒，状态 %s，问接口 %d 次" % (time.time() - began, report["status"], source.request_count))
print({k: v for k, v in report.items() if isinstance(v, int)})
print("没成的季", report["failed_scopes"][:20], len(report["failed_scopes"]))
for kind in ("rejected", "held", "suspected"):
    rows = report.get(kind) or []
    if isinstance(rows, list):
        print(kind, len(rows), collections.Counter(str(r.get("reason")) for r in rows if isinstance(r, dict)).most_common(12))
(root / (run + ".json")).write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print("全部结果写在", root / (run + ".json"))
