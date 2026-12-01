# T110 离线交付与重放

[事前协议 v1](T110-absence-protocol.md) 已固定分析规则。[输入原件清单](T110-absence-inputs.json)
记录 `a95c8618c3ba793573aba603c49348529abe624e` 的模型参数、数据清单和伤停分片摘要。

## Claude 或审查者交付

准备独立的目录或 Release 附件，保留以下布局。

```text
t110-input/
  t110-bundle.json
  zucai.db
  feed_manifest.json
  state/apif_fixture_index.jsonl
  state/stats_rows_manifest.json
  state/audit/injuries_ingest_audit.csv
  state/injuries_captures/<原文件名>.json.gz
```

SQLite 从固定数据提交恢复，保留训练所需的原表和赛果可知时间。技术表可裁为六联赛，保留
`apif_fixture_index` 与 `match_injuries` 的原编号、行版本和采集字段。关闭 SQLite，确认没有 WAL/journal。
复制清单中的原索引、审计 CSV 和六联赛的相关整页回执，沿用原字节和原路径。应包含这些回执引用的伤停行版本，
单独用首次及最后出现时刻无法恢复中间整页。交付说明记录恢复命令、来源分片的哈希和派生 SQLite 的哈希。

在 `t110-bundle.json` 写入来源的完整 `archive_commit` 和 `files_sha256` 对象。
对象的键为相对目录路径，值为对应文件原字节的 64 位小写 SHA-256，清单本身除外。
审查者把离线包链接、总包哈希以及制作说明写在 T110 的 PR。2026 赛季后补名单如取得，请另交同格式的补充包，
标明后补使用的数据提交和运行链接。补充包只用于赛前和赛后对照。

## 运行

收到所有者点名的事前审查与离线包后，在 T110 分支执行：

```sh
PYTHONPATH=src python -m zucai.t110_absence_replay \
  --bundle /path/to/t110-input \
  --protocol-review-url 'https://github.com/qw5563680/FOOTBALL/pull/298#issuecomment-REPLACE' \
  --out /path/to/new-output
```

有补充包时加入 `--supplement /path/to/t110-addendum`。每次使用新输出目录，保留首次回放的 `run.json`。
`coverage.json` 先记录对上率。进入检验之前，`selection.json` 先记录选中的 β。
送审时提交 README 和 SHA256 清单。完整 `result.json`、白名单逐场结果与名单出处表放数据分支或 Release 附件，
在 README 写路径和哈希。
