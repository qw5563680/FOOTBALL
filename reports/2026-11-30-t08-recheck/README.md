# T08 离线复验与德乙赛季对照

对应 [任务 #285](https://github.com/qw5563680/FOOTBALL/issues/285)。固定代码 `aedbd64d4e4192b8d0653b6ffc223e2e52df4312`，固定生产数据 `1dcaa36163976e782d1147aaf7a982cc1a728642`。法乙首验样本已达标，美职两场补齐了原件比分证据，德乙一季核到 306 场收盘价对照。复验使用固定 Git 归档及 [DeepSeek 取证回执](https://github.com/qw5563680/FOOTBALL/pull/286#issuecomment-7274049064)。

## 法乙与美职

| 场次 | 开球（UTC） | 竞彩 90 分钟赛果 | FD 证据 | 生产数据中的来源编号 | 归档收盘价组数 |
| --- | --- | --- | --- | --- | ---: |
| `jc:2041249` 格勒诺布 vs 阿纳西 | 2026-09-04 18:00 | 1:2 | F2 第 40 行，开球一致 | `fd:F2:20260904:grenoble:annecy` | 3 |
| `jc:2041725` 费城 vs 奥兰多 | 2026-09-26 23:30 | 4:2 | USA 第 6209 行，开球和 4:2 一致 | `apif:1490496` | 3 |
| `jc:2041729` 圣何塞 vs 波特兰 | 2026-09-27 02:30 | 3:1 | USA 第 6217 行，开球和 3:1 一致 | `apif:1490509` | 3 |
| `jc:2041724` 纽约红牛 vs 圣路易城 | 2026-09-26 23:30 | 竞彩记录为取消 | 没有同主客候选 | 空 | 0 |

在全库按联赛、球队 ID 和开球前后 3 小时查询，两队无论正反排序，每场均只找到表中的一条记录。当前导入器只在既有来源编号为空时写入 FD 编号。即使已有 API-Football 编号，FD 的收盘价也能写到原竞彩记录。两场美职在取证时已复读 CSV 并列出原始行号、开球、比分和赔率。逐场与固定归档比较，开球、比分和 B365、Avg、Max 三组收盘价一致。两场的独立 FD 关联仍未落库。

| 联赛 | 首验的匹配数 | 固定原分母，直接保存 FD 编号 | 固定原分母，有 FD 编号或收盘价 | 已完赛样本，有 FD 编号或收盘价 |
| --- | ---: | ---: | ---: | ---: |
| 法乙 | 5/6 | 6/6 | 6/6 | 6/6 |
| 美职 | 16/19 | 16/19 | 18/19（94.74%） | 18/18 |

原分母包含一条美职取消记录。按原分母，美职的 FD 数据覆盖为 94.74%，仍低于 95%。按已完赛场次计算为 18/18。直接保存 FD 编号和复验确认存在 FD 数据是两项不同证据，原验收口径照录。

[首验候选](../2026-11-02-t08-acceptance/gap_diagnostics.json) · [导入器](https://github.com/qw5563680/FOOTBALL/blob/aedbd64d4e4192b8d0653b6ffc223e2e52df4312/src/zucai/sources/fd_ingest.py#L251-L264) · [法乙来源编号](https://github.com/qw5563680/FOOTBALL/blob/1dcaa36163976e782d1147aaf7a982cc1a728642/state/matches.jsonl#L147632) · [美职来源编号](https://github.com/qw5563680/FOOTBALL/blob/1dcaa36163976e782d1147aaf7a982cc1a728642/state/matches.jsonl#L147981-L147986) · [美职收盘价](https://github.com/qw5563680/FOOTBALL/blob/1dcaa36163976e782d1147aaf7a982cc1a728642/state/closing_odds.jsonl#L99824-L99838)

## 德乙 2025/26 对照

API-Football 归档参数为 `79/2025`，单页 308 场，含 306 场常规赛和 2 场附加赛。固定生产数据保存了这 308 场赛果，收盘价覆盖为 0。把取证回执列出的 306 场逐条与 API-Football 原件核对，比赛编号、UTC 开球、全场比分和轮次均一致。回执按 `Europe/London` 解释 CSV 时间，覆盖英国夏令时和冬令时。回执报告 CSV 独有 0 场、比分冲突 0 场、无法配对 0 场。接口独有的 2 场为附加赛。

取证回执统计 306 场常规赛均有完整 B365C、AvgC 和 MaxC 胜平负收盘价，BFEC 覆盖 285 场，PSC 覆盖 90 场。该季已有完整常规赛赛果，D2 的新增价值是这 306 场的历史价格对照。

| 原件 | 抓取时间（UTC） | SHA-256 |
| --- | --- | --- |
| [德乙 D2.csv](https://football-data.co.uk/mmz4281/2526/D2.csv) | 2026-11-30 09:15:14 | `8bfb275286d7d620c20c7fdb164e4447e114be3de94b8372b7ac3773d71581ef` |
| [美职 USA.csv](https://football-data.co.uk/new/USA.csv) | 2026-11-30 09:15:16 | `2c745dabb44de4bfc5f4fc7456b8f0774711aeba0cff1311f670ae41a18345c9` |

两份 FD 原件的抓取时间和哈希来自 [取证回执](https://github.com/qw5563680/FOOTBALL/pull/286#issuecomment-7274049064)。回执载明原件由取证方本地保存。下方命令复算项目已有数据和回执逐场表。CSV 原始字节的哈希与时区还原，可由持有原件的一方复核。此次离线复验未写生产库。是否将这 306 场收盘价导入历史对照，待证据审查后决定。

[德乙 API-Football 原件](https://github.com/qw5563680/FOOTBALL/blob/1dcaa36163976e782d1147aaf7a982cc1a728642/state/catalogue/43565204451-1/backfill/api-football/2026-11-14/fixtures_061439768185Z_c7709f51234b44e59bcc4ddde54b9c3b.json) · [T08 原件清单](../2026-11-02-t08-acceptance/source_manifest.json) · [供应商目录](https://www.football-data.co.uk/germanym.php)

## 复现

在项目代码根目录运行。将 `FEED_REPO` 指向持有固定数据提交的本地仓库，将 `EVIDENCE_FILE` 指向保存的取证评论正文。命令只读本地文件和固定 Git 对象。

```bash
FEED_REPO=/path/to/football-feeds EVIDENCE_FILE=/path/to/comment-7274049064.md python - <<'PY'
import json
import os
import re
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

data_rev = '1dcaa36163976e782d1147aaf7a982cc1a728642'
first = Path('reports/2026-11-02-t08-acceptance')

def snapshot(path):
    return subprocess.check_output(
        ['git', '-C', os.environ['FEED_REPO'], 'show', f'{data_rev}:{path}'],
        encoding='utf-8',
    )

def rows(path):
    return [json.loads(line) for line in snapshot(path).splitlines() if line]

matches = {row[0]: row for row in rows('state/matches.jsonl')}
results = {row[0]: row[1:3] for row in rows('state/results.jsonl')}
closing_rows = rows('state/closing_odds.jsonl')
closing = Counter(row[0] for row in closing_rows)
gaps = json.loads((first / 'gap_diagnostics.json').read_text(encoding='utf-8'))
linked = json.loads((first / 'time_evidence.json').read_text(encoding='utf-8'))

for div in ('F2', 'USA'):
    first_links = next(item['comparison_rows'] for item in linked if item['div_code'] == div)
    ids = {row['jc_match_id'] for row in first_links}
    for gap in gaps[div]:
        match_id = gap['jc']['match_id']
        ids.add(match_id)
        match = matches[match_id]
        kickoff = datetime.fromisoformat(match[5])
        candidates = [
            row[0] for row in matches.values()
            if row[2] == match[2] and set(row[3:5]) == set(match[3:5])
            and abs((datetime.fromisoformat(row[5]) - kickoff).total_seconds()) <= 10800
        ]
        print(match_id, match[7], results.get(match_id), match[-1], closing[match_id], candidates)
    with_fd_id = {mid for mid in ids if (matches[mid][-1] or '').startswith('fd:')}
    with_fd_data = with_fd_id | {mid for mid in ids if closing[mid]}
    finished = {mid for mid in ids if matches[mid][7] == 'finished'}
    print(div, len(ids), len(with_fd_id), len(with_fd_data), len(finished & with_fd_data), len(finished))

d2 = [
    row for row in matches.values()
    if row[2] == '德乙' and '2025-07-01' <= row[5][:10] < '2026-07-01'
    and row[7] == 'finished' and row[0] in results
]
print('D2', Counter(row[1] for row in d2), sum(bool(closing[row[0]]) for row in d2))

evidence = Path(os.environ['EVIDENCE_FILE']).read_text(encoding='utf-8')
d2_rows = [line.split(' | ') for line in evidence.splitlines()
           if re.match(r'^\d{2}/\d{2}/\d{4} \| ', line)]
apif_path = ('state/catalogue/43565204451-1/backfill/api-football/2026-11-14/'
             'fixtures_061439768185Z_c7709f51234b44e59bcc4ddde54b9c3b.json')
apif = {str(row['fixture']['id']): row for row in json.loads(snapshot(apif_path))['response']}
ids = {row[4] for row in d2_rows}
assert len(d2_rows) == len(ids) == 306
assert all(apif[key]['league']['round'] == 'Final' for key in apif.keys() - ids)
assert len(apif.keys() - ids) == 2
for _, kickoff, _, score, provider_id, round_name, _ in d2_rows:
    fixture = apif[provider_id]
    actual_kickoff = datetime.fromisoformat(fixture['fixture']['date'])
    assert actual_kickoff == datetime.strptime(kickoff, '%Y-%m-%d %H:%M%z')
    assert score == f"{fixture['goals']['home']}-{fixture['goals']['away']}"
    assert round_name == fixture['league']['round']
print('D2 source comparison', len(ids), 'additional play-offs', len(apif.keys() - ids))

books = {'B365': 'B365C', 'Avg': 'AvgC', 'Max': 'MaxC'}
for raw_number, match_id in [(6209, 'jc:2041725'), (6217, 'jc:2041729')]:
    witness = next(line for line in evidence.splitlines() if line.startswith(f'- **第 {raw_number} 行**'))
    local_time = datetime.strptime(re.search(r'`([^`]+)`', witness)[1], '%d/%m/%Y %H:%M')
    assert local_time.replace(tzinfo=ZoneInfo('Europe/London')) == datetime.fromisoformat(matches[match_id][5])
    assert list(map(int, re.search(r'\*\*(\d+):(\d+) H\*\*', witness).groups())) == results[match_id]
    archived = {book: (home, draw, away) for mid, book, pool, home, draw, away, basis in closing_rows
                if mid == match_id and pool == 'had' and basis == 'publisher_closing'}
    for book, column in books.items():
        prices = re.search(rf'{column} ([\d.]+)/([\d.]+)/([\d.]+)', witness).groups()
        assert tuple(map(float, prices)) == archived[book]
    print('USA source comparison', match_id, results[match_id], sorted(books))
PY
```
