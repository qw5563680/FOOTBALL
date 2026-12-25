# T218-2 试改：几样小试（断网，目录是造的，不是真的）
# 用法：t2182_unit.py <副本根目录> <11-14 真目录 apif-raw.json> <造的目录 json> <数据分支副本根> <临时目录> <造的更早一份> <造的坏一份>
import hashlib, json, shutil, sys, tempfile
from datetime import date, datetime, UTC
from pathlib import Path
sys.path.insert(0, sys.argv[1] + "/src")
from zucai import stats_scope as S
from zucai.cloud_catalogue_backfill import catalogue_scopes, _catalogue
from zucai.cloud_catalogue import parse_apif_catalogue, _json_bytes
from zucai.season_refresh import preview, _registered, directory_due, directory_read
from zucai.league_registry import load_registry

real, synth, arc = Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
reg = load_registry()
out = {}

def root_with(raw_path, run="t2182-new", older=()):
    """一份只有目录的假数据根：指针指向 raw_path 那份回答；older 是另外存着的更早几份。"""
    root = Path(tempfile.mkdtemp(dir=sys.argv[5]))
    for name, path, seen in older:
        other = root / "state/catalogue" / name
        other.mkdir(parents=True)
        (other / "apif-raw.json").write_bytes(Path(path).read_bytes())
        (other / "apif-meta.json").write_text(json.dumps(dict(fetched_at_utc=seen)))
    folder = root / "state/catalogue" / run
    folder.mkdir(parents=True)
    raw = Path(raw_path).read_bytes()
    (folder / "apif-raw.json").write_bytes(raw)
    parsed = parse_apif_catalogue(raw, raw_path=f"state/catalogue/{run}/apif-raw.json")
    parsed["provenance"] = dict(fetched_at_utc="2026-12-22T19:00:00.000000Z", raw_sha256=hashlib.sha256(raw).hexdigest())
    payload = _json_bytes(parsed)
    (folder / "apif.json").write_bytes(payload)
    (root / "state/catalogue/latest.json").write_text(json.dumps(dict(version=1, providers=dict(apif=dict(
        path=f"state/catalogue/{run}/apif.json", sha256=hashlib.sha256(payload).hexdigest(),
        raw_sha256=hashlib.sha256(raw).hexdigest(), run_id=run)))))
    return root

base = S._catalogue(S.CATALOGUE_PATH)
# 1 真的 11-14 目录叠上去，和代码里那张逐项相同
r_old = root_with(real, "old")
t_old = S.season_table(r_old)
out["1 用 11-14 真目录叠出来的表 == 代码里那张"] = (t_old["leagues"] == base["leagues"] and t_old["season_windows"] == base["season_windows"])
# 2 没有数据目录 / 目录读不出来 → 代码里那张
out["2a 没有数据目录 → 代码里那张"] = S.season_table(None) is base
empty = Path(tempfile.mkdtemp(dir=sys.argv[5]))
out["2b 数据目录里没有指针 → 代码里那张"] = S.season_table(empty) is base
bad = root_with(real, "bad"); (bad / "state/catalogue/bad/apif-raw.json").write_bytes(b"{}")
out["2c 原件被改过（SHA 不符）→ 和代码里那张一样，82 项全记成停住"] = (S.season_table(bad) == {k: base[k] for k in ("leagues", "season_windows")}, len(S.directory_held(bad)), sorted(set(S.directory_held(bad).values())))
# 3 造的新目录
r_new = root_with(synth, "new")
t = S.season_table(r_new)
w = t["season_windows"]
out["3a 欧冠 2026 结束日"] = (base["season_windows"]["2"]["2026"], "→", w["2"]["2026"])
out["3b 欧罗巴 2026 结束日"] = (base["season_windows"]["3"]["2026"], "→", w["3"]["2026"])
out["3c 挪甲多出 2027 季"] = ("2027" in base["season_windows"]["104"], "→", w["104"].get("2027"))
out["3d 葡超 2026 伤停标志"] = (base["leagues"]["94"]["2026"]["injuries"], "→", t["leagues"]["94"]["2026"]["injuries"])
out["3e 德国杯改了名：还用老表那一份"] = t["leagues"]["81"] == base["leagues"]["81"] and w["81"] == base["season_windows"]["81"]
out["3f 意大利杯不见了：还用老表那一份"] = t["leagues"]["137"] == base["leagues"]["137"] and w["137"] == base["season_windows"]["137"]
out["3f2 这份目录认不了的赛事和原因"] = S.directory_held(r_new)
changed = sorted(c for c in base["leagues"] if t["leagues"][c] != base["leagues"][c] or w[c] != base["season_windows"][c])
out["3g 和老表不同的赛事编号（应只有 2、3、45、73、94、104）"] = changed
k = datetime(2027, 2, 16, 20, tzinfo=UTC)
out["3h 2027-02-16 欧冠比赛的赛季：老表 / 新表"] = (S.catalogue_season(2, k), S.catalogue_season(2, k, t))
k2 = datetime(2027, 2, 18, 20, tzinfo=UTC)
out["3i 2027-02-18 欧罗巴比赛的赛季：老表 / 新表"] = (S.catalogue_season(3, k2), S.catalogue_season(3, k2, t))
out["3j 葡超 2026 伤停：老表 / 新表"] = (S.unsupported_reason(94, 2026, "injuries"), S.unsupported_reason(94, 2026, "injuries", table=t))
# 4 一个采集进程用一张表，用完还原
S.use_directory(r_new); a = S.catalogue_season(2, k); S.use_directory(None); b = S.catalogue_season(2, k)
out["4 采集进程设了新表 / 还原以后"] = (a, b)
# 5 排整季刷新：改名、不见的只停那一项
def cat(path):
    parsed = parse_apif_catalogue(Path(path).read_bytes())
    return ({row["id"]: row for row in parsed["leagues"]}, dict(path="state/catalogue/x/apif.json", sha256="0" * 64))
p_old = catalogue_scopes(arc, "apif", registry=reg)
p_new = catalogue_scopes(arc, "apif", registry=reg, catalogue=cat(synth))
old_s = {(c, s["season"]) for c, s in p_old["scopes"]}; new_s = {(c, s["season"]) for c, s in p_new["scopes"]}
out["5a 整季范围：老目录 / 新目录"] = (len(old_s), len(new_s))
out["5b 新目录多出的范围"] = sorted(new_s - old_s)
out["5c 新目录少掉的范围（改名、不见的赛事）"] = sorted({c for c, _ in old_s - new_s})
out["5d 新目录停下的赛事和原因"] = [(m["code"], m["reason"][:14]) for m in p_new["missing"] if m not in p_old["missing"]]
try:
    catalogue_scopes(arc, "apif", "81", registry=reg, catalogue=cat(synth)); out["5e 点名要改了名的德国杯"] = "没报错（不对）"
except ValueError as exc:
    out["5e 点名要改了名的德国杯"] = "照旧报错：" + str(exc)
# 6 比分刷新的预览：新目录带来的新赛季当天就排上
day = date(2026, 12, 23)
v_old = preview(arc, day, registry=reg)
v_new = preview(arc, day, registry=reg, catalogue=cat(synth))
out["6a 今天要刷新的赛季：老目录 / 新目录"] = (len(v_old["refresh"]), len(v_new["refresh"]))
out["6b 只在新目录里要刷新的"] = sorted(set(v_new["refresh"]) - set(v_old["refresh"]))
out["6c 只在老目录里要刷新的"] = sorted(set(v_old["refresh"]) - set(v_new["refresh"]))
out["6d 「要重新探测目录」名单：老 / 新"] = (len(v_old["reprobe"]), len(v_new["reprobe"]))
# 7 哪天该读：真数据分支上，上一次读到是 11-14
rows = {}
out["7a 数据分支上次读到目录的日子"] = directory_read(arc, rows)
out["7b 12-23 该不该读"] = directory_due(arc, rows, day)
rows["leagues"] = dict(day="2026-12-23", outcome="unchanged", attempts=1, last_date="2026-12-23")
out["7c 当天读过没变：当天 / 6 天后 / 7 天后"] = (directory_due(arc, rows, day), directory_due(arc, rows, date(2026, 12, 29)), directory_due(arc, rows, date(2026, 12, 30)))
rows["leagues"] = dict(day="2026-12-23", outcome="failed", attempts=2, last_date="2026-11-14")
out["7d 当天失败 2 次：当天还试 / 失败 3 次：当天不试、第二天再试"] = (directory_due(arc, rows, day), directory_due(arc, dict(leagues=dict(rows["leagues"], attempts=3)), day), directory_due(arc, dict(leagues=dict(rows["leagues"], attempts=3)), date(2026, 12, 24)))
# 8 「有没有变」只比我们登记的赛事
codes = set(reg["providers"]["apif"])
doc = json.loads(real.read_bytes())
other = next(r for r in doc["response"] if str(r["league"]["id"]) not in codes); other["league"]["name"] += " X"
tmp = Path(tempfile.mkdtemp(dir=sys.argv[5])) / "o.json"; tmp.write_text(json.dumps(doc))
out["8a 没登记的赛事改了名：算不算变"] = _registered(tmp.read_bytes(), reg) != _registered(real.read_bytes(), reg)
out["8b 造的新目录：算不算变"] = _registered(synth.read_bytes(), reg) != _registered(real.read_bytes(), reg)
# 9 一项赛事有一季读不出来：只停那一项
older, broken = Path(sys.argv[6]), Path(sys.argv[7])
r_bad = root_with(broken, "broken")
tb = S.season_table(r_bad)
out["9a 英超有一季开关不是真假值：停住的赛事"] = S.directory_held(r_bad)
out["9b 英超用老表那一份 / 欧冠照样用新的"] = (tb["leagues"]["39"] == base["leagues"]["39"], tb["season_windows"]["2"]["2026"])
try:
    S.crop_catalogue(broken.read_bytes(), set(base["leagues"])); out["9c 主干现在的做法（整张一起裁）"] = "没报错"
except ValueError as exc:
    out["9c 主干现在的做法（整张一起裁）"] = "整张都不要：" + str(exc)
# 10 这一份认不了的赛事，用上一份认得了的
r_two = root_with(synth, "newer", older=[("older", older, "2026-12-16T19:00:00.000000Z"), ("oldest", real, "2026-11-14T05:43:31.759471Z")])
t2 = S.season_table(r_two)
out["10a 德国杯（新的一份里改了名）2026 结束日：老表 / 上一份 / 现在用的"] = (base["season_windows"]["81"]["2026"][1], "2027-05-22", t2["season_windows"]["81"]["2026"][1])
out["10b 意大利杯（新的一份里没有）2026 结束日：老表 / 上一份 / 现在用的"] = (base["season_windows"]["137"]["2026"][1], "2027-05-12", t2["season_windows"]["137"]["2026"][1])
out["10c 欧冠（两份都有）2026 结束日：上一份 02-10 / 新的一份 02-24 / 现在用的"] = t2["season_windows"]["2"]["2026"][1]
out["10d 停住名单照最新一份报"] = S.directory_held(r_two)
# 11 去掉十一月那条伤停名单以后
out["11a 日职 2025 伤停：老表 / 2027"] = (S.unsupported_reason(98, 2025, "injuries"), S.unsupported_reason(98, 2027, "injuries"))
out["11b 葡超 2026 伤停：老表 / 造的新目录"] = (S.unsupported_reason(94, 2026, "injuries"), S.unsupported_reason(94, 2026, "injuries", table=t))
from zucai.stats_schedule import injury_units, plan, unsupported
def daily(root):
    S.use_directory(root)
    try:
        now = datetime(2026, 12, 23, 2, 40, tzinfo=UTC)
        sel = plan(None, None, "injuries", now)
        return sorted((u["league"], u["season"]) for u in injury_units(sel, now=now) if unsupported(u, {"unsupported": {}}) is None)
    finally:
        S.use_directory(None)
d_old, d_new = daily(r_old), daily(r_new)
out["11c 每天问伤停的赛事：老目录几项 / 造的新目录几项 / 多出来的"] = (len(d_old), len(d_new), sorted(set(d_new) - set(d_old)), "少掉的", sorted(set(d_old) - set(d_new)))
for key, value in out.items():
    print(key, "：", value)
