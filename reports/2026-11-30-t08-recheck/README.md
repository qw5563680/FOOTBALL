# T104 T08 离线复验与德乙赛季对照

[任务单](../../docs/tasks/T104-t08-recheck-fr2-mls-d2.md) · [首次复验 #286](https://github.com/qw5563680/FOOTBALL/pull/286) · [原件 Release](https://github.com/qw5563680/FOOTBALL/releases/tag/evidence-t104)

2026-12-01 使用固定代码 `aedbd64d4e4192b8d0653b6ffc223e2e52df4312`、固定数据 `1dcaa36163976e782d1147aaf7a982cc1a728642` 复算。法乙关联 6/6。美职有 FD 数据 18/19，低于 95%，两场重放后已有 APIF 关联保留，FD 编号仍未独立落库。德乙 306 场常规赛与 APIF 逐场一致，各有三组完整收盘价，这 306 场均在现有模型训练样本中。该季在固定归档中没有已经发布的赛前预测可供计分。

## 法乙与美职

| 场次 | 开球（UTC） | 竞彩 90 分钟赛果 | FD 证据 | 生产数据中的来源编号 | 归档收盘价组数 |
| --- | --- | --- | --- | --- | ---: |
| `jc:2041249` 格勒诺布 vs 阿纳西 | 2026-09-04 18:00 | 1:2 | 首次复验 F2 第 40 行，开球一致 | `fd:F2:20260904:grenoble:annecy` | 3 |
| `jc:2041725` 费城 vs 奥兰多 | 2026-09-26 23:30 | 4:2 | USA 第 6209 行，开球和 4:2 一致 | `apif:1490496` | 3 |
| `jc:2041729` 圣何塞 vs 波特兰 | 2026-09-27 02:30 | 3:1 | USA 第 6217 行，开球和 3:1 一致 | `apif:1490509` | 3 |
| `jc:2041724` 纽约红牛 vs 圣路易城 | 2026-09-26 23:30 | 竞彩记录为取消 | 没有同主客候选 | 空 | 0 |

| 联赛 | 首验匹配数 | 固定原分母，直接保存 FD 编号 | 固定原分母，有 FD 编号或收盘价 | 已完赛样本，有 FD 编号或收盘价 |
| --- | ---: | ---: | ---: | ---: |
| 法乙 | 5/6 | 6/6 | 6/6 | 6/6 |
| 美职 | 16/19 | 16/19 | 18/19（94.74%） | 18/18 |

美国原件按 `Season=2026`、日期和主客的原名定位，先核对开球，再到固定数据核对 90 分钟比分与三组胜平负收盘价。

| `USA.csv` 原文 | CSV 当地时间（英国时区） | FD 场次编号 | B365 收盘 | Avg 收盘 | Max 收盘 |
| --- | --- | --- | --- | --- | --- |
| Philadelphia Union vs Orlando City | 27/09/2026 00:30 | `fd:USA:20260926:philadelphia-union:orlando-city` | 1.68 / 4.90 / 4.80 | 1.62 / 4.75 / 4.75 | 1.57 / 4.50 / 4.75 |
| San Jose Earthquakes vs Portland Timbers | 27/09/2026 03:30 | `fd:USA:20260927:san-jose-earthquakes:portland-timbers` | 2.04 / 4.30 / 3.40 | 2.00 / 4.20 / 3.25 | 1.96 / 4.10 / 3.25 |

用原件里的两行和已有生效别名在临时 SQLite 副本调用 `import_fd_games` 两次。每次都报告 `linked_existing=2`、`closing_groups=6`、`inserted=0`、拒绝和疑似重复各 0。窗口内每场各有唯一竞彩候选。导入回传提议的 FD 编号，提交后重新读副本仍只有原有 APIF 编号。两场没有新增 FD 比赛行或独立关联，比分、三组收盘价、比赛总行数与导入前一致。

原因是现行导入器对唯一竞彩候选仅在 `match.counterpart_id` 为空时写 FD 编号。这两场的该字段已保存 APIF 编号，`linked_existing` 仍会增加。最小修复范围是持久化一条带证据的 FD 编号到现有竞彩比赛的独立关联，保留已有 APIF 编号和统一比赛 ID。独立关联应核对双方、开球、来源原件哈希，复跑不得重复。现有 FD 技术统计关联入口未包含 USA，赛果关联表也没有 FD 到竞彩的写入方向。本任务记录现状，修复另立任务单。 [导入器](https://github.com/qw5563680/FOOTBALL/blob/aedbd64d4e4192b8d0653b6ffc223e2e52df4312/src/zucai/sources/fd_ingest.py#L251-L264) · [FD 技术统计联赛范围](https://github.com/qw5563680/FOOTBALL/blob/aedbd64d4e4192b8d0653b6ffc223e2e52df4312/src/zucai/fd_stats_links.py#L18-L31) · [赛果关联来源方向](https://github.com/qw5563680/FOOTBALL/blob/aedbd64d4e4192b8d0653b6ffc223e2e52df4312/src/zucai/result_source_links.py#L18-L20)

按原分母，美职的 FD 数据覆盖率为 94.74%，低于 95%。`jc:2041724` 保持官方取消状态，计入原分母，单列已完赛口径。 [首验候选](../2026-11-02-t08-acceptance/gap_diagnostics.json) · [法乙来源编号](https://github.com/qw5563680/FOOTBALL/blob/1dcaa36163976e782d1147aaf7a982cc1a728642/state/matches.jsonl#L147632) · [美职来源编号](https://github.com/qw5563680/FOOTBALL/blob/1dcaa36163976e782d1147aaf7a982cc1a728642/state/matches.jsonl#L147981-L147986) · [美职收盘价](https://github.com/qw5563680/FOOTBALL/blob/1dcaa36163976e782d1147aaf7a982cc1a728642/state/closing_odds.jsonl#L99824-L99838)

## 德乙 2025/26 对照

API-Football 单页 `79/2025` 原件有 308 场完赛。以 18 队各 34 场的主客方向和准确开球序列验证球队对照的唯一性。随后按双方球队编号与准确开球一一配对，最后核对比分。固定数据库中的 308 场均与 APIF 原件的主客、开球、比分一致。首验留存的 6 场竞彩锚点开球均在 2026 年 9–10 月，属于另一赛季。

| 分类 | 场数 |
| --- | ---: |
| FD 与库内同场一致 | 306 |
| FD 独有 | 0 |
| 库内独有 | 2（附加赛 `apif:1545405`、`apif:1545406`） |
| 冲突 | 0 |
| 无法确认 | 0 |
| 库内该季竞彩比赛／收盘价覆盖 | 0／0 |
| FD B365／Avg／Max 完整收盘价 | 306／306／306 |
| FD BFE／PS 完整收盘价 | 285／90 |

306 场中，英国夏令时 150 场、冬令时 156 场。抽取各三个不同日期，FD 原件时间按 `Europe/London` 转换后与库内开球相同。

| 时段 | FD 日期和开球 | APIF 场次编号 | 库内 UTC 开球 |
| --- | --- | --- | --- |
| 夏令 | 01/08/2025 19:30 | `apif:1388614` | 2025-08-01 18:30 |
| 夏令 | 02/08/2025 12:00 | `apif:1388617` | 2025-08-02 11:00 |
| 夏令 | 03/08/2025 12:30 | `apif:1388619` | 2025-08-03 11:30 |
| 冬令 | 26/10/2025 12:30 | `apif:1388696` | 2025-10-26 12:30 |
| 冬令 | 31/10/2025 17:30 | `apif:1388707` | 2025-10-31 17:30 |
| 冬令 | 01/11/2025 12:00 | `apif:1388708` | 2025-11-01 12:00 |

[德乙 APIF 原件](https://github.com/qw5563680/FOOTBALL/blob/1dcaa36163976e782d1147aaf7a982cc1a728642/state/catalogue/43565204451-1/backfill/api-football/2026-11-14/fixtures_061439768185Z_c7709f51234b44e59bcc4ddde54b9c3b.json) · [首验六场锚点](../2026-11-02-t08-acceptance/gap_diagnostics.json)

### 模型样本分母与继续回填的价值

固定数据里的最新德乙冻结模型 `46294031076-1` 使用 `apif,jc`，训练记录为 4,717 场。按其原训练截点 `2026-11-29T18:35:02.571221Z` 用现有样本读取和筛选函数重算，也是 4,717 场。该季训练样本为 308 场，其中 **306/308** 可按比赛 ID 配对收盘价，两场附加赛没有报价，FD 常规赛覆盖 **306/306**。这些是训练资料的重合数，不能用来报告预测成绩。固定发布清单最早运行在 2026-11-02，该季 306 场常规赛的**已发布赛前预测配对为 0/306**。 [冻结训练记录](https://github.com/qw5563680/FOOTBALL/blob/1dcaa36163976e782d1147aaf7a982cc1a728642/models/46294031076-1/%E5%BE%B7%E4%B9%99.train.json) · [发布清单](https://github.com/qw5563680/FOOTBALL/blob/1dcaa36163976e782d1147aaf7a982cc1a728642/forecast_manifest.json)

建议先决定是否利用已核对的这一季做独立历史回测对照。为补赛果不用扩大回填，固定库已有该季完整赛果。若以后明确要建立跨赛季收盘价对照，一季是一个 CSV，直接 HTTP 200 时约一次请求，重定向另计。按本季规模每完整季最多增加约 306 场带收盘价的候选，下一季的身份、时间和报价覆盖仍须逐场核实。即使本季 306 场在已批准的历史回测中全部配对，距现行 500 场配对数门槛也还差至少 194 场。多季原件有增加对照样本的价值，是否继续由所有者决定。收盘价仅供对照。 [德乙现有训练与评价配置](../../data/model/params.json) · [回测门槛](https://github.com/qw5563680/FOOTBALL/blob/aedbd64d4e4192b8d0653b6ffc223e2e52df4312/src/zucai/predict/parameters.py#L27-L33)

## 由原件复算

可从同一 Release 下载两份原件和取证说明。以下是本次实际读取的文件、原始响应完成时间和 SHA-256。

| 原件 | 原始响应完成时间（UTC） | 字节数 | SHA-256 |
| --- | --- | ---: | --- |
| [D2-2526.csv](https://github.com/qw5563680/FOOTBALL/releases/download/evidence-t104/D2-2526.csv) | 2026-11-30T09:15:14.519101Z | 157,989 | `8bfb275286d7d620c20c7fdb164e4447e114be3de94b8372b7ac3773d71581ef` |
| [USA.csv](https://github.com/qw5563680/FOOTBALL/releases/download/evidence-t104/USA.csv) | 2026-11-30T09:15:16.563680Z | 797,132 | `2c745dabb44de4bfc5f4fc7456b8f0774711aeba0cff1311f670ae41a18345c9` |
| [德乙 APIF 79/2025 响应](https://github.com/qw5563680/FOOTBALL/blob/1dcaa36163976e782d1147aaf7a982cc1a728642/state/catalogue/43565204451-1/backfill/api-football/2026-11-14/fixtures_061439768185Z_c7709f51234b44e59bcc4ddde54b9c3b.json) | 2026-11-14T06:14:39.768185Z | — | `7a214f142191006d47e0d0cd8ddcf11035cab0e47153ec9bfc0e2694f016b9c1` |

[Release 取证说明](https://github.com/qw5563680/FOOTBALL/releases/download/evidence-t104/README.txt) 记录两份 FD 原件的供应商 URL、取证时段和 HTTP 200。复算只读取 Release 和固定 Git 对象。记录未发送供应商请求、未触发 Actions，生产库和 `D2=unverified` 保留原状。

在固定代码的项目根目录及已装好 `.[model]` 的 Python 环境运行。先准备持有 `1dcaa361…` 及相关文件对象的本地数据仓库，设为 `FEED_REPO`。把两份 Release 文件下载到同一目录，设为 `EVIDENCE_DIR`。命令核验 Git 文件哈希，只恢复赛果、队伍、比赛、收盘价及三个关联表到临时目录。美职导入只写临时库，德乙只读取现有训练样本并核对分母。

```bash
PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 GIT_NO_LAZY_FETCH=1 \
FEED_REPO=/path/to/feeds EVIDENCE_DIR=/path/to/release-files python - <<'PY'
import csv
import hashlib
import io
import json
import math
import os
import sqlite3
import subprocess
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from zucai.cloud_feeds import TABLES, check_db
from zucai.db import get_engine, init_db
from zucai.fd_stats_archive import restore_fd_links
from zucai.league_registry import provider_config
from zucai.models import FdStatsLink, Match
from zucai.predict.backtest import read_history
from zucai.predict.pooled import select_training_history
from zucai.result_source_identity import restore_result_identities
from zucai.result_source_links import restore_result_links
from zucai.sources.fd_ingest import fd_match_id, import_fd_games
from zucai.sources.football_data import ALIASES_PATH, LEAGUES_PATH, FootballDataCoUk, local_kickoff, read_json

revision = '1dcaa36163976e782d1147aaf7a982cc1a728642'
feed = os.environ['FEED_REPO']
evidence = Path(os.environ['EVIDENCE_DIR'])
acceptance = Path('reports/2026-11-02-t08-acceptance')
source = ('state/catalogue/43565204451-1/backfill/api-football/2026-11-14/'
          'fixtures_061439768185Z_c7709f51234b44e59bcc4ddde54b9c3b.json')
def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def fixed(path):
    return subprocess.check_output(['git', '-C', feed, 'show', f'{revision}:{path}'])

def verified_blob(path, manifest):
    data = fixed(path)
    assert sha(data) == manifest['files'][path], path
    return data

def fd_original(name, expected):
    data = (evidence / name).read_bytes()
    assert sha(data) == expected, name
    print(name, len(data), sha(data))
    return data

d2_blob = fd_original(
    'D2-2526.csv', '8bfb275286d7d620c20c7fdb164e4447e114be3de94b8372b7ac3773d71581ef')
usa_blob = fd_original(
    'USA.csv', '2c745dabb44de4bfc5f4fc7456b8f0774711aeba0cff1311f670ae41a18345c9')
manifest = json.loads(fixed('feed_manifest.json'))
apif_meta = json.loads(verified_blob(source + '.meta.json', manifest))
apif_blob = verified_blob(source, manifest)
assert apif_meta['status_code'] == 200 and apif_meta['sha256'] == sha(apif_blob)
print('APIF 79/2025', apif_meta['fetched_at_utc'], sha(apif_blob))
apif = json.loads(apif_blob)
assert apif['parameters'] == {'league': '79', 'season': '2025'}
assert apif['errors'] == [] and apif['paging'] == {'current': 1, 'total': 1}
assert apif['results'] == len(apif['response']) == 308

league = provider_config('fd')
assert read_json(LEAGUES_PATH)['D2']['status'] == 'unverified' and 'D2' not in league
parser = FootballDataCoUk(session=object(), store=object(), leagues=league, div_code='USA')
usa_rows = parser.parse(usa_blob)
aliases = read_json(ALIASES_PATH)
usa_witness = {
    'jc:2041725': ('Philadelphia Union', 'Orlando City', '2026-09-26T23:30:00+00:00'),
    'jc:2041729': ('San Jose Earthquakes', 'Portland Timbers', '2026-09-27T02:30:00+00:00'),
}
usa_games = {}
for match_id, lookup in usa_witness.items():
    game, = (g for g in usa_rows if g.season == '2026'
             and (g.home_raw, g.away_raw, g.kickoff_utc.isoformat()) == lookup)
    usa_games[match_id] = game

# Match by exact, explicit club IDs and clock. A score is checked after matching.
fd_to_api = {
    'Bielefeld': 188, 'Bochum': 176, 'Braunschweig': 744, 'Darmstadt': 181,
    'Dresden': 183, 'Elversberg': 1660, 'Fortuna Dusseldorf': 158,
    'Greuther Furth': 178, 'Hannover': 166, 'Hertha': 159, 'Holstein Kiel': 191,
    'Kaiserslautern': 745, 'Karlsruhe': 785, 'Magdeburg': 179, 'Nurnberg': 171,
    'Paderborn': 185, 'Preußen Münster': 1313, 'Schalke 04': 174,
}
by_pair_time, by_pair = defaultdict(list), defaultdict(list)
for row in apif['response']:
    assert row['league']['id'] == 79 and row['league']['season'] == 2025
    assert row['fixture']['status']['short'] == 'FT'
    pair = tuple(row['teams'][side]['id'] for side in ('home', 'away'))
    by_pair[pair].append(row)
    by_pair_time[pair, datetime.fromisoformat(row['fixture']['date'])].append(row)
d2_rows = list(csv.DictReader(io.StringIO(d2_blob.decode('utf-8-sig')), strict=True))
assert all(row['Div'] == 'D2' for row in d2_rows)
assert set(fd_to_api) == {r[s] for r in d2_rows for s in ('HomeTeam', 'AwayTeam')}
assert len(set(fd_to_api.values())) == len(fd_to_api) == 18
# Confirm the exact 34-round home/away kickoff signature of each club independently
# of team-name spelling and of FT scores. The two play-offs have a different round label.
fd_slots, apif_slots = defaultdict(set), defaultdict(set)
for row in d2_rows:
    kickoff = local_kickoff(row['Date'], row['Time'], 'Europe/London')
    for side, column in [('home', 'HomeTeam'), ('away', 'AwayTeam')]:
        fd_slots[row[column]].add((side, kickoff))
for row in apif['response']:
    if row['league']['round'].startswith('Regular Season - '):
        kickoff = datetime.fromisoformat(row['fixture']['date'])
        for side in ('home', 'away'):
            apif_slots[row['teams'][side]['id']].add((side, kickoff))
for club, team in fd_to_api.items():
    assert len(fd_slots[club]) == 34
    assert [n for n, slots in apif_slots.items() if slots == fd_slots[club]] == [team]
print('D2 exact club kickoff signatures', len(fd_to_api))

counts, books = Counter(), Counter()
paired, time_witnesses = {}, defaultdict(list)
for row in d2_rows:
    pair = tuple(fd_to_api[row[s]] for s in ('HomeTeam', 'AwayTeam'))
    when = local_kickoff(row['Date'], row['Time'], 'Europe/London')
    local = when.astimezone(ZoneInfo('Europe/London'))
    candidates = by_pair_time[pair, when]
    if len(candidates) > 1:
        counts['unresolved'] += 1
        continue
    if not candidates:
        counts['unresolved' if by_pair[pair] else 'fd_only'] += 1
        continue
    candidate = candidates[0]
    pair_id = f"apif:{candidate['fixture']['id']}"
    score = tuple(int(row[s]) for s in ('FTHG', 'FTAG'))
    if (score != tuple(candidate['score']['fulltime'][s] for s in ('home', 'away'))
            or pair_id in paired):
        counts['conflict'] += 1
        continue
    counts['matched'] += 1
    paired[pair_id] = row
    time_witnesses[bool(local.dst())].append((row['Date'], row['Time'], pair_id, when.isoformat()))
    for book in ('B365', 'Avg', 'Max', 'BFE', 'PS'):
        columns = [row[f'{book}C{k}'] for k in 'HDA']
        if all(columns) and all(math.isfinite(float(n)) and float(n) > 1 for n in columns):
            books[book] += 1
raw_matches = {f"apif:{r['fixture']['id']}": r for r in apif['response']}
unpaired = raw_matches.keys() - paired.keys()
counts['database_only'] = len(unpaired)
assert counts == Counter(matched=306, database_only=2)
assert {raw_matches[k]['league']['round'] for k in unpaired} == {'Final'}
assert books == Counter(B365=306, Avg=306, Max=306, BFE=285, PS=90)
print('D2', dict(counts), dict(books), 'playoffs', sorted(unpaired))
for clock, witnesses in sorted(time_witnesses.items()):
    assert len(witnesses) >= 3
    by_day = {}
    for witness in witnesses:
        by_day.setdefault(witness[0], witness)
    print('D2 summer' if clock else 'D2 winter', len(witnesses), *list(by_day.values())[:3], sep='\n')

with tempfile.TemporaryDirectory(prefix='t104-replay-') as temp:
    archive = Path(temp)
    tables = tuple(t for t in TABLES if t != 'odds')
    engine = get_engine(archive / 'copy.db')
    init_db(engine)
    with sqlite3.connect(archive / 'copy.db') as db:
        db.execute('PRAGMA foreign_keys=ON')
        for table in tables:
            columns = manifest['columns'][table]
            raw = verified_blob(f'state/{table}.jsonl', manifest)
            db.executemany(
                f"INSERT INTO {table} ({','.join(columns)}) "
                f"VALUES ({','.join('?' for _ in columns)})",
                (json.loads(line) for line in raw.splitlines()))
            assert db.execute(f'SELECT count(*) FROM {table}').fetchone()[0] == manifest['counts'][table]
        for name, restore in (
            ('result_source_links', restore_result_links),
            ('result_source_identities', restore_result_identities),
            ('fd_stats_links', restore_fd_links),
        ):
            path = f'state/{name}.jsonl'
            target = archive / path
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(verified_blob(path, manifest))
            restore(db, archive, manifest)
        check_db(db)

        gaps = json.loads((acceptance / 'gap_diagnostics.json').read_bytes())
        links = json.loads((acceptance / 'time_evidence.json').read_bytes())
        first_divisions = {r['div_code']: r['comparison_rows'] for r in links}
        for div, expected in (('F2', (6, 6, 6, 6, 6)), ('USA', (19, 16, 18, 18, 18))):
            ids = {r['jc_match_id'] for r in first_divisions[div]} | {
                r['jc']['match_id'] for r in gaps[div]}
            keys = f"({','.join('?' for _ in ids)})"
            matched = db.execute(
                f"""SELECT m.match_id,m.status,m.counterpart_id,
                            EXISTS(SELECT 1 FROM closing_odds o WHERE o.match_id=m.match_id
                                   AND basis='publisher_closing' AND pool='had')
                    FROM matches m WHERE m.match_id IN {keys}""", tuple(ids)).fetchall()
            backed = [(status, (counterpart or '').startswith('fd:'), bool(closing))
                      for _, status, counterpart, closing in matched]
            actual = (len(matched), sum(fd for _, fd, _ in backed),
                      sum(fd or close for _, fd, close in backed),
                      sum(status == 'finished' and (fd or close) for status, fd, close in backed),
                      sum(status == 'finished' for status, _, _ in backed))
            assert actual == expected
            print(div, actual, 'cancelled', [r[0] for r in matched if r[1] == 'cancelled'])
            for gap in gaps[div]:
                match_id = gap['jc']['match_id']
                before = db.execute('SELECT league,home_team_id,away_team_id,kickoff_utc '
                                    'FROM matches WHERE match_id=?', (match_id,)).fetchone()
                name, home, away, kickoff = before
                candidates = db.execute('SELECT match_id,kickoff_utc FROM matches WHERE league=? '
                                        'AND ((home_team_id=? AND away_team_id=?) '
                                        'OR (home_team_id=? AND away_team_id=?))',
                                        (name, home, away, away, home))
                nearby = [mid for mid, when in candidates if abs(datetime.fromisoformat(when) -
                          datetime.fromisoformat(kickoff)) <= timedelta(hours=3)]
                assert nearby == [match_id]

        season_rows = db.execute("""
            SELECT m.match_id,m.source,m.kickoff_utc,r.home_goals,r.away_goals,
                   h.aliases,a.aliases,EXISTS(SELECT 1 FROM closing_odds o WHERE o.match_id=m.match_id)
            FROM matches m JOIN results r USING(match_id)
            JOIN teams h ON h.id=m.home_team_id JOIN teams a ON a.id=m.away_team_id
            WHERE m.league='德乙' AND m.status='finished'
              AND m.kickoff_utc >= '2025-07-01T00:00:00'
              AND m.kickoff_utc < '2026-07-01T00:00:00'""").fetchall()
        assert {r[0] for r in season_rows} == raw_matches.keys()
        for mid, src, start, h, a, home_aliases, away_aliases, closing in season_rows:
            match = raw_matches[mid]
            assert not closing and src == 'apif'
            assert datetime.fromisoformat(start) == datetime.fromisoformat(match['fixture']['date'])
            assert (h, a) == tuple(match['score']['fulltime'][s] for s in ('home', 'away'))
            for side, names in [('home', home_aliases), ('away', away_aliases)]:
                team = match['teams'][side]['id']
                club_aliases = json.loads(names)
                assert any(alias in club_aliases for alias in
                           (f'apif:德乙:team:{team}', f'apif:team:{team}')), (mid, side, team)
        print('D2 production', len(season_rows), 'JC=0 closing=0',
              'T08 six anchors', [r['jc']['match_id'] for r in gaps['D2']])

        def observed(mid):
            return db.execute("""
                SELECT m.kickoff_utc,r.home_goals,r.away_goals,m.counterpart_id,
                       m.home_team_id,m.away_team_id,m.league
                FROM matches m JOIN results r USING(match_id) WHERE m.match_id=?""", (mid,)).fetchone()

        usa_before = {}
        for mid, game in usa_games.items():
            kickoff, h, a, counterpart, home, away, division = observed(mid)
            closing = {
                book: (h, d, a) for book, h, d, a in db.execute("""
                    SELECT bookmaker,h,d,a FROM closing_odds
                    WHERE match_id=? AND pool='had' AND basis='publisher_closing'""", (mid,))}
            candidates = db.execute("""
                SELECT match_id,home_team_id,away_team_id,kickoff_utc FROM matches
                WHERE league=? AND ((home_team_id=? AND away_team_id=?)
                                OR (home_team_id=? AND away_team_id=?))""",
                (division, home, away, away, home)).fetchall()
            nearby = [r[0] for r in candidates
                      if abs(datetime.fromisoformat(r[3]) - game.kickoff_utc) <= timedelta(hours=3)]
            assert nearby == [mid], nearby
            usa_before[mid] = (kickoff, h, a, counterpart, closing)
            assert game.kickoff_utc == datetime.fromisoformat(kickoff)
            assert game.full == (h, a) and closing == game.closing
            print('USA original', mid, game.season, game.row_number, fd_match_id(game),
                  game.kickoff_utc.isoformat(), game.full, counterpart, closing)

    with Session(engine) as session:
        snapshot_rows = {mid: session.get(Match, mid).counterpart_id for mid in usa_games}
        assert snapshot_rows == {'jc:2041725': 'apif:1490496', 'jc:2041729': 'apif:1490509'}
        archived_links = session.connection().exec_driver_sql("""
            SELECT provider_match_id,counterpart_id
            FROM result_source_links WHERE counterpart_id IN ('jc:2041725','jc:2041729')""").all()
        assert not archived_links
        seen = datetime.fromisoformat('2026-11-30T09:15:16.563680Z')
        options = dict(seen=seen, assume=timedelta(hours=2), aliases=aliases, leagues=league)
        for attempt in range(2):
            result = import_fd_games(session, usa_games.values(), **options)
            print('USA import', attempt + 1,
                  {k: result[k] for k in ('linked_existing', 'inserted', 'closing_groups',
                                          'rejected_rows', 'suspected_duplicates')},
                  [(r['jc_id'], r['fd_id']) for r in result['links']], snapshot_rows)
            assert result['linked_existing'] == 2
            assert result['closing_groups'] == 6
            assert result['inserted'] == 0
            assert not result['rejected_rows'] and not result['suspected_duplicates']
            assert all(session.get(Match, fd_match_id(game)) is None for game in usa_games.values())
            assert all(session.get(FdStatsLink, fd_match_id(game)) is None
                       for game in usa_games.values())
            assert {mid: session.get(Match, mid).counterpart_id for mid in usa_games} == snapshot_rows
        session.commit()

    with sqlite3.connect(archive / 'copy.db') as db:
        for mid, before in usa_before.items():
            same = observed(mid)[:4]
            closing = {k: (h, d, a) for k, h, d, a in db.execute(
                'SELECT bookmaker,h,d,a FROM closing_odds WHERE match_id=?', (mid,))}
            assert (*same, closing) == before
        assert db.execute('SELECT count(*) FROM matches').fetchone()[0] == manifest['counts']['matches']
        check_db(db)

    with Session(engine) as session:
        assert {mid: session.get(Match, mid).counterpart_id for mid in usa_games} == snapshot_rows
        history = read_history(session, '德乙', 'apif,jc')
        latest = json.loads(fixed('forecast_manifest.json'))
        run = latest['runs']['46294031076-1']
        model = run['leagues']['德乙']
        train_record = json.loads(verified_blob(model['training_json_path'], latest))
        assert train_record['training_rows'] == model['training_rows'] == 4717
        assert train_record['cutoff_utc'] == model['training_cutoff_utc']
        training = select_training_history(history, datetime.fromisoformat(model['training_cutoff_utc']))
        assert len(training) == model['training_rows']
        identifiers = set(training.match_id)
        assert len(paired.keys() & identifiers) == 306 and raw_matches.keys() <= identifiers
        print('D2 existing model training membership', len(paired.keys() & identifiers),
              'of D2 CSV', len(paired), 'of this season', len(raw_matches), 'all training', len(training))
        first = min(datetime.fromisoformat(r['generated_utc']) for r in latest['runs'].values())
        assert first >= datetime.fromisoformat('2026-07-01T00:00:00Z')
        print('D2 season frozen pre-kickoff forecasts = 0; archive begins', first.isoformat())
    engine.dispose()
PY
```
