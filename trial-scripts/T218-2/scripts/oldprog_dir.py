# 用某一版程序去读「存过新目录的存档」。用法：oldprog_dir.py <程序根目录> <存档目录> <临时目录>
import json, sys, tempfile
from datetime import date
from pathlib import Path
sys.path.insert(0, sys.argv[1] + "/src")
from zucai.cloud_feeds import archive_info, restore_feeds
from zucai.season_refresh import preview, progress
from zucai.cloud_catalogue import _previous_pointers
from zucai.identity_retry_plan import _proofs

archive = Path(sys.argv[2])
info = archive_info(archive)
names = sorted(k for k in info["files"] if k.startswith("state/catalogue/"))
print("存档清单读过了；目录文件", len(names), "个，其中新目录的：", [n for n in names if "/apif" in n.split("state/catalogue/")[1]])
work = Path(tempfile.mkdtemp(dir=sys.argv[3]))
db = work / "data/zucai.db"
restore_feeds(archive, db)
root = db.parent
rows = progress(root)
print("进度表读过了；目录那一行：", {k: rows["leagues"][k] for k in ("outcome", "attempts", "raw_path", "day", "last_date")})
plan = preview(root, date.fromisoformat(rows["leagues"]["day"]))
print("比分刷新预览读过了：今天要刷", sorted(plan["refresh"]), "今天已刷/跳过", plan["skipped"])
pointers, errors = _previous_pointers(root)
print("指针复核：", sorted(pointers), errors)
errs = []
print("身份重试读原件清单：", len(list(_proofs(root, errs))), "条，报错", errs)
