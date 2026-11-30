# T08 首轮离线复验

对应 [任务 #285](https://github.com/qw5563680/FOOTBALL/issues/285)。固定代码 `aedbd64d4e4192b8d0653b6ffc223e2e52df4312`，固定生产数据 `1dcaa36163976e782d1147aaf7a982cc1a728642`。阶段结论为法乙原样本达标，美职已补到两场的 FD 收盘价，德乙等同赛季 CSV 原件。以下复验只读取 Git 归档。

## 法乙与美职

| 场次 | 开球（UTC） | 竞彩 90 分钟赛果 | 首验的 FD 候选 | 生产数据中的来源编号 | 归档收盘价组数 |
| --- | --- | --- | --- | --- | ---: |
| `jc:2041249` 格勒诺布 vs 阿纳西 | 2026-09-04 18:00 | 1:2 | F2 第 40 行，开球一致 | `fd:F2:20260904:grenoble:annecy` | 3 |
| `jc:2041725` 费城 vs 奥兰多 | 2026-09-26 23:30 | 4:2 | USA 第 6209 行，开球一致 | `apif:1490496` | 3 |
| `jc:2041729` 圣何塞 vs 波特兰 | 2026-09-27 02:30 | 3:1 | USA 第 6217 行，开球一致 | `apif:1490509` | 3 |
| `jc:2041724` 纽约红牛 vs 圣路易城 | 2026-09-26 23:30 | 竞彩记录为取消 | 没有同主客候选 | 空 | 0 |

在全库按联赛、球队 ID 和开球前后 3 小时查询，两队无论正反排序，每场均只找到表中的一条记录。当前导入器只在既有来源编号为空时写入 FD 编号。即使已有 API-Football 编号，FD 的收盘价也能写到原竞彩记录。两场美职目前具备同场候选和收盘价归档，完整 FD CSV 的比分尚未复读，也没有查到保存这两场 FD 编号的独立绑定记录。

| 联赛 | 首验的匹配数 | 固定原分母，直接保存 FD 编号 | 固定原分母，有 FD 编号或收盘价 | 已完赛样本，有 FD 编号或收盘价 |
| --- | ---: | ---: | ---: | ---: |
| 法乙 | 5/6 | 6/6 | 6/6 | 6/6 |
| 美职 | 16/19 | 16/19 | 18/19（94.74%） | 18/18 |

原分母包含一条美职取消记录，两种口径均保留。美职的收盘价覆盖数字仅作为辅助证据，原任务的逐场关联验收仍需复核。

[首验候选](../2026-11-02-t08-acceptance/gap_diagnostics.json) · [导入器](https://github.com/qw5563680/FOOTBALL/blob/aedbd64d4e4192b8d0653b6ffc223e2e52df4312/src/zucai/sources/fd_ingest.py#L251-L264) · [法乙来源编号](https://github.com/qw5563680/FOOTBALL/blob/1dcaa36163976e782d1147aaf7a982cc1a728642/state/matches.jsonl#L147632) · [美职来源编号](https://github.com/qw5563680/FOOTBALL/blob/1dcaa36163976e782d1147aaf7a982cc1a728642/state/matches.jsonl#L147981-L147986) · [美职收盘价](https://github.com/qw5563680/FOOTBALL/blob/1dcaa36163976e782d1147aaf7a982cc1a728642/state/closing_odds.jsonl#L99824-L99838)

## 德乙 2025/26 对照的基线

API-Football 归档参数为 `79/2025`，单页 308 场，全部完赛，含 306 场常规赛和 2 场附加赛。生产数据在 2025 年 7 月 1 日 UTC 至 2026 年 7 月 1 日 UTC 之间保存了这 308 场赛果，其中 0 场有独立归档的收盘价。首验只归档了德乙 2026/27 样本的采集清单。供应商列有 2025/26 的 `D2.csv`，目前缺该赛季 CSV 的合规归档原件，时区、逐场覆盖差额和可配对收盘价数量待复验。

[德乙 API-Football 原件](https://github.com/qw5563680/FOOTBALL/blob/1dcaa36163976e782d1147aaf7a982cc1a728642/state/catalogue/43565204451-1/backfill/api-football/2026-11-14/fixtures_061439768185Z_c7709f51234b44e59bcc4ddde54b9c3b.json) · [T08 原件清单](../2026-11-02-t08-acceptance/source_manifest.json) · [供应商目录](https://www.football-data.co.uk/germanym.php)

## 复现

在项目代码根目录运行。将 `FEED_REPO` 指向已有数据分支提交的本地仓库路径。脚本用 Python 标准库读取固定 Git 对象。

```bash
FEED_REPO=/path/to/football-feeds python - <<'PY'
import json
import os
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path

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
closing = Counter(row[0] for row in rows('state/closing_odds.jsonl'))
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
PY
```
