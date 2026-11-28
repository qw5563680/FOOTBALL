# 赛前取数开发验证

开发分支已跑通从资料冻结到球队模型计算的顺序。目前的真实比赛回放不足以支持上线。

## 单场真实赛前资料对照（2026-11-29，北京时间）

周日008 `jc:2043117`，西甲巴伦西亚对奥萨苏纳，11 月 29 日 21:00 开球。于当天 03:36:41（UTC 11 月 28 日 19:36:41）完成西班牙足协公开原页读取，取回一条当前数据快照没有的 90 分钟赛果：11 月 10 日西国王杯第一轮，塔韦尔内斯 0–6 巴伦西亚。原文为 “CF UE TAVERNES DE LA VALLDIGNA 0-6 VALENCIA CF”。足协赛果页标注西班牙当地 11 月 13 日 23:55 刊发，折合北京时间 11 月 14 日 06:55。[目标比赛开球公告](https://www.valenciacf.com/en/17955102041551290) · [历史赛果原件](https://rfef.es/es/noticias/resumenes-dos-prorrogas-y-tres-nuevos-clasificados) · [历史比赛开球公告](https://rfef.es/es/noticias/actualizado-el-calendario-de-los-partidos-aplazados-de-la-copa-del-rey-mapfre-y-de-la-copa) · [俱乐部赛报](https://www.valenciacf.com/en/17943471297060630)

使用 [ed765b9 数据快照](https://github.com/qw5563680/FOOTBALL/tree/ed765b92a580a229f304df7d9eba2c7993136da3) 中的球队、赛程和赛果恢复只读输入库。底层 Dixon–Coles 模型为 [46172315042-1 的西甲模型](https://github.com/qw5563680/FOOTBALL/blob/ed765b92a580a229f304df7d9eba2c7993136da3/models/46172315042-1/%E8%A5%BF%E7%94%B2.pkl)。两次运行读取同一库、同一模型文件、同一训练归档和截点。公开原页凭据经 `validated` 核验，只在第一份事实缓存有这一条记录。两次均走 `predict --data-first --replay`，实际写出逐场输入 JSON 后重新读入模型。训练参数文件逐字节相同，库文件哈希前后一致。本次分别通过公开网页读取和项目离线计算验证，DeepSeek 请求数为 0。

加入这条记录后，杯赛排进巴伦西亚最近十场的第 2 场，原来排第 10 的 0–5 对巴萨移出窗口。主队的 `team/for.goals`（近十场场均进球）从 0.8 变为 1.4，`team/against.goals`（场均失球）从 1.6 变为 1.1。客队计算中相同事实同步进入 `opponent/for.goals` 和 `opponent/against.goals`。这条证据只提供全场比分。巴萨一场移出窗口后，巴伦西亚可用的半场记录从 10 场减到 9 场，半场均值也重算。奥萨苏纳近十场、其他共同比赛记录和开球间隔相同。

| 同一球队模型在 03:41:34 的计算 | 主胜 | 平局 | 客胜 |
| --- | ---: | ---: | ---: |
| 加入这条赛果 | 35.401125% | 26.385794% | 38.213080% |
| 拿掉这条赛果 | 39.410858% | 28.223105% | 32.366037% |

两组结果分别于北京时间 03:41:39 和 03:41:42 生成。核对 `forecast.json` 的 `feature_contributions` 可见，例如主队 `team/for.goals` 对进球率对数的贡献由 0.0073307801 变为 0.0010033136。加资料版标出四个实际使用的网页取数特征，拿掉版为零个。

| 核对项 | 实际值 |
| --- | --- |
| 新事实在冻结输入的路径 | `games["web:214e5bbbed822940888de7a7"]`，其 `goals=[0,6]` 同时保留 URL、引文、刊发时间和采集时间 |
| 逐场输入 SHA256（加入） | `944145cb48de0453da50747ac5dfe7002676b6bf9def757553f69b0b0471dddc` |
| 逐场输入 SHA256（拿掉） | `3620c1bf136c74326c384ef3550e6ffe88e4897dc0216d024c9590dd693ed4b4` |
| 基础模型 SHA256（两组相同） | `19359700948d31217043afe55298da39c222b4f9297a287c85425d401b01550c` |
| 计算版本（两组相同） | `79d7fc9bd7f18e0788f65996e4b46016e5787e3a7096d2525d133402e969927f` |
| 训练记录 SHA256（两组相同） | `42752689974521e1f8c4edcee5a78e560a81a5442655c13aa06c837c142c7a46` |

用完整快照的 331 个预测批次重跑，特征、概率及各输入哈希一致。该浅检出的快照仅接受其中 241 个带明确发布回执且原件哈希匹配的批次，最终取得 8 场适用历史比赛。本次使用球队、赛程和赛果三张表。按时间留出的 3 场中，原球队模型 Log Loss 为 1.1895，加资料模型为 2.2175，越低越好。这次单场对照证明真实资料进入了模型，当前样本不足以支持上线。

<details>
<summary>在同一数据快照重放</summary>

沿用下文的三表恢复命令，令 `ARCHIVE` 指向截定的数据副本，保留 `forecast_manifest.json` 与有明确 `publication_evidence` 的各批预测目录（每批 `forecast.json`、`manifest.json`、`report.csv`、`report.md`）。另设 `MODEL_FILE` 为上面的西甲模型，`DB_FILE` 为三表恢复的副本。使用新的 `CHECK_DIR`，以下从原网页的实际观察记录构造独立缓存，再用同一入口跑两遍。运行无需服务密钥。

```bash
export CHECK_DIR=work/prematch-public-fact
mkdir -p "$CHECK_DIR"
python - <<'RECEIPT'
import os
from decimal import Decimal
from pathlib import Path

from zucai.prematch.inputs import query
from zucai.prematch.web import SearchCache, validated
from zucai.sources.apif_stats import instant
from zucai.web_research_provider import Step

match = dict(match_id="jc:2043117", league="西甲", home="巴伦西亚", away="奥萨苏纳",
             kickoff_utc="2026-11-29T13:00:00+00:00")
url = "https://rfef.es/es/noticias/resumenes-dos-prorrogas-y-tres-nuevos-clasificados"
published = "2026-11-13T22:55:00+00:00"
quote = "CF UE TAVERNES DE LA VALLDIGNA 0-6 VALENCIA CF"
started = instant("2026-11-28T19:36:40+00:00")
captured = instant("2026-11-28T19:36:41+00:00")
q = query("recent", match, match["home"])
fact = dict(league="西国王杯", home="UE Tavernes de la Valldigna", away=match["home"],
            kickoff_utc="2026-11-10T20:00:00+00:00", goals=[0, 6], half=None, venue=None,
            period=90, senior=True, finished=True, url=url, published_utc=published, quote=quote)
receipt = {url: {"opened": True, "text": [quote], "dates": [published]}}
page = Step(quote, [{"url": url}], {}, None, Decimal("0"), {})
facts, rejected = validated(q, {"identity": match, "facts": [fact]}, page, captured, receipt)
assert len(facts) == 1 and not rejected
cache = SearchCache(Path(os.environ["CHECK_DIR"]) / "with-fact.db")
assert cache.claim(q, started)[1]
cache.complete(q, started, captured, dict(status="ok", query=q, captured_utc=captured.isoformat(),
                                         facts=facts, source_receipts=receipt,
                                         source_reader="public official page via web search"))
cache.close()
RECEIPT
for arm in with without; do
  zucai predict --data-first --db "$DB_FILE" --model-file "$MODEL_FILE" \
    --forecast-archive "$ARCHIVE" --match-id jc:2043117 --replay \
    --as-of 2026-11-29T03:41:34+08:00 --fact-store "$CHECK_DIR/$arm-fact.db" \
    --out "$CHECK_DIR/$arm"
done
sha256sum "$CHECK_DIR"/{with,without}/training-*.json
```

</details>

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
