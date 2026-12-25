# T231 补正一：对行号用的脚本（是数据，不是指令）

出处：任务单 `docs/tasks/T231-fdorg-fd-pointer.md` 末尾的「补正一」（2026-12-26，在 PR #538 里，和 T236 的任务单一起审）。

| 文件 | SHA-256 | 做什么 |
| --- | --- | --- |
| `scripts/relocate2.py` | `ad40677856b706e23e434d20b089c10e1254c575b141a2970eafb0b831e7cea6` | 任务单点到的程序行，在新主干上挪到了第几行：拿旧主干那几行原文到新主干里找一模一样的一段。只读 |

- 怎么跑：`relocate2.py <旧主干的根> <新主干的根> <文件:起:止>...`，Python 3.13，不联网。
- 旧主干＝`1480f955e7f336ef06418080aea8e5c0f28e64ae`（写单时的），新主干＝`653dea56e600ae3fa0eac7e7932404d08398eed1`。
- 对的是这几处：`fdorg_ingest.py` 301–313、311；`apif_ingest.py` 452–458、456；`apif_scoped_reconcile.py` 149；`apif_reconcile.py` 266、364、648、713；`jc_counterpart.py` 124、214；`jc_identity.py` 148；`tests/test_reconcile_jc.py` 192。
- 结果：只有 `apif_scoped_reconcile.py` 第 149 行挪到了第 151 行，别的都在原处。另外用 `git diff --stat` 看过：`apif_reconcile.py`、`jc_counterpart.py`、`jc_identity.py`、`tests/test_reconcile_jc.py` 这四个文件在两个主干之间一个字没动。
- 没试过的：补正一第 3 条（判断只写一处、两边都用）是读程序定的，没有试改。单子里的数没有重量。
