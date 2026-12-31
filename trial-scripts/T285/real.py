"""拿真存档把每月复盘那三份写一遍，和参考的三份逐字节比。在仓库副本里带依赖、断网跑（PYTHONPATH 指到副本的 src）。

用法：real.py <存档文件夹> <放赔率小库的文件，没有就现做> [参考三份的文件夹]
存档怎么取看 HANDOVER.md。会在存档里写 scoreboard/monthly_review/，手写那一段要空着才对得上单子里的 SHA-256。
"""
import hashlib, json, logging, sqlite3, sys, time
from pathlib import Path

from zucai.scoreboard import command, monthly_review
from zucai.scoreboard import score as _score
from zucai.scoreboard.score import instant

logging.basicConfig(level=logging.INFO)
# 存档没下全（少了模型文件），这里不核对预测清单；预测本身照读。
_score.verify_forecasts = lambda archive: json.loads((Path(archive) / "forecast_manifest.json").read_text())
A, db, want = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]) if len(sys.argv) > 3 else None
at = instant(json.loads((A / "scoreboard/monthly.json").read_text())["as_of_utc"])
t = time.time(); forecasts = command.load_forecasts(A, at, publications={}); print("读预测", len(forecasts), round(time.time() - t, 1), "秒", flush=True)
if not db.exists():
    c = sqlite3.connect(db); ids = set(); n = 0
    c.execute("create table matches(match_id text primary key, source text)")
    c.execute("create table odds(id integer primary key, match_id text, pool text, line real, selection text, price real, snapshot_utc text)")
    for path in sorted((A / "state/odds").glob("*.jsonl")):
        for line in open(path, encoding="utf-8"):
            r = json.loads(line); ids.add(r[1]); n += 1
            c.execute("insert into odds(match_id,pool,line,selection,price,snapshot_utc) values(?,?,?,?,?,?)", r[1:7])
    c.executemany("insert into matches values(?,'jc')", [(i,) for i in ids]); c.execute("create index i on odds(match_id,pool)"); c.commit(); c.close(); print("赔率行", n)
scored = [json.loads(line) for line in open(A / "scoreboard/scored.jsonl", encoding="utf-8")]
scored = [r for r in scored if r.get("validation_status") != "experimental_unadopted"]
t = time.time(); prices = monthly_review.quotes(db, scored); print("读赔率", len(prices), round(time.time() - t, 1), "秒")
t = time.time(); monthly_review.update(A, forecasts, at, prices); print("写页", round(time.time() - t, 1), "秒")
for p in sorted((A / "scoreboard/monthly_review").glob("*.md")):
    print(p.name, len(p.read_text(encoding="utf-8")), hashlib.sha256(p.read_bytes()).hexdigest(), "" if want is None else p.read_bytes() == (want / p.name).read_bytes())
