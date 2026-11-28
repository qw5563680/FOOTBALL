# 赛前取数开发验证

开发分支已跑通从资料冻结到球队模型计算的顺序。目前的真实比赛回放不足以支持上线。

## 贝蒂斯对巴列卡诺的历史回放

场次 `jc:2043091` 于北京时间 2026-11-28 21:00 开球。回放截点为 20:31。数据版本为 [27e754d](https://github.com/qw5563680/FOOTBALL/tree/27e754da8e265c2cb4e74d6ac96a7fb8a9c21f09)，基础模型取该版本的 `models/46137121095-1/西甲.pkl`。

| 核验项 | 结果 |
| --- | --- |
| 赛前可还原的比赛历史 | 贝蒂斯 10/10 场，巴列卡诺 9/10 场 |
| 实际进入运算的资料 | 双方常规时间进失球、半场进失球、前后两场的开球间隔 |
| 当时可验证的网页资料 | 此次回放未提供当时的联网事实缓存，入模网页特征为 0，服务请求为 0。数据库仅恢复球队、赛程和赛果三张表 |
| 该版本西甲可用于最终拟合的已结算比赛 | 7 场 |
| 预留用于比较的比赛 | 3 场。此前已有赛果可供拟合的有 2 场 |
| 三场胜平负 Log Loss，越低越好 | 原球队模型 1.2384，加资料模型 1.9158，三等分 1.0986 |
| 同三场多分类 Brier，越低越好 | 原球队模型 0.7750，加资料模型 1.1682，三等分 0.6667 |

三场编号为 `jc:2042941`、`jc:2042947`、`jc:2043064`。回放结果在这三场更差。网页伤停、首发或射正能否提高准确率仍待有赛前网页快照后的同场检验。

## 复现这次数据范围

把上面的数据版本浅检出到 `../cloud-data`，保留已发布预测旁边的 `manifest.json`、`report.md`、`report.csv`。此次仅使用有实际发布回执的预测。若提供额外的旧 Git 发布历史或技术行，训练样本可能变化。在开发分支项目根目录用一个新的本地目录运行。

```bash
mkdir -p work/data-first-replay
python - <<'PY'
import json
import sqlite3
from pathlib import Path
from zucai.cloud_feeds import TABLES
from zucai.db import get_engine, init_db

database = Path("work/data-first-replay/matches.db")
engine = get_engine(database)
init_db(engine)
engine.dispose()
with sqlite3.connect(database) as db:
    for table in ("teams", "matches", "results"):
        columns = TABLES[table]
        placeholders = ",".join("?" for _ in columns)
        query = f"INSERT INTO {table} ({','.join(columns)}) VALUES ({placeholders})"
        with Path(f"../cloud-data/state/{table}.jsonl").open(encoding="utf-8") as source:
            db.executemany(query, (json.loads(line) for line in source))
PY
zucai predict --data-first --db work/data-first-replay/matches.db \
  --model-file ../cloud-data/models/46137121095-1/西甲.pkl --forecast-archive ../cloud-data \
  --match-id jc:2043091 --replay --as-of 2026-11-28T20:31:00+08:00 \
  --out work/data-first-replay/result
```

本次输入文件 SHA256 为 `4400d1912bae001d5ee0deac6aaa8ea7abf87a99263f337ac20013e1a6a15632`。若另外恢复技术行或提供历史网页缓存，即为不同的输入，须单独记录。

## 联网流程的离线验证

`pytest -q tests/test_prematch_data_first.py` 使用合成的供应商响应和项目真实的模型代码。测试检验资料文件先于预测生成、改动有来源的停赛人数会改变模型胜率、重新运行共用缓存、开赛和时间截点，以及只收到搜索摘要时追取原页。正式服务对真实新比赛的资料覆盖率尚待赛前实测。
