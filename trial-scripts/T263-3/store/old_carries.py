"""断网：主干（没有这一张）的程序，拿带着十三个裁判文件的存档还原、再导出，文件还在不在、变没变。
用法：old_carries.py <出口文件夹>（PYTHONPATH 指主干的 src）"""
import sys, json, hashlib
from datetime import date
from pathlib import Path
from zucai.cloud_feeds import export_feeds, restore_feeds, archive_info
from zucai.db import get_engine, init_db
import importlib.util
assert importlib.util.find_spec("zucai.referees") is None, "这份程序里已经有裁判了"
out = Path(sys.argv[1]); a, b = out / "a", out / "b"
db = a / "data/feeds.db"; db.parent.mkdir(parents=True); e = get_engine(db); init_db(e); e.dispose()
names = [f"apif_referees_{m}.csv" for m in "jan feb mar apr may jun jul aug sep oct nov dec".split()] + ["apif_referee_sources.csv"]
audit = db.parent / "state/audit"; audit.mkdir(parents=True, exist_ok=True)
for n in names: (audit / n).write_text(f"provider_match_id,captured_utc,referee\n1,2026-12-01T00:00:00.000000Z,{n}\n", encoding="utf-8")
arc = a / "archive"; export_feeds(db, arc, date(2026, 12, 31), "one"); info = archive_info(arc)
print("导出带上", sum(f"state/audit/{n}" in info["files"] for n in names), "/ 13")
fresh = b / "data/feeds.db"; restore_feeds(arc, fresh)
print("还原带上", sum((fresh.parent / "state/audit" / n).read_bytes() == (audit / n).read_bytes() for n in names), "/ 13 一个字节不差")
arc2 = b / "archive"; export_feeds(fresh, arc2, date(2027, 1, 1), "two"); info2 = archive_info(arc2)
print("再导出一样", sum(info2["files"][f"state/audit/{n}"] == info["files"][f"state/audit/{n}"] for n in names), "/ 13")
