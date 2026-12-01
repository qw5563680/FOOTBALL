# T110 离线回放输入包（仅交接用，不合并进 main）

- 文件：`t110-input-a95c8618.tar.zst`（tar + zstd，34,382,296 字节），SHA-256 `2683d885568d03d20e13de9a6fdfe001178af2d5818cc3d2b78b9d83101cda93`
- 解开后是 `t110-input/` 目录，布局按 #298 的 `docs/experiments/T110-absence-replay-runbook.md`；
  其中 `t110-bundle.json`（本目录另放一份副本 `t110-bundle-a95c8618.json`）SHA-256 `e2aa03dbf3564e8e7c44e469b1008df93cbe5bc2cc23d5a5d893310109af01c3`。
- 来源：数据分支提交 `a95c8618c3ba793573aba603c49348529abe624e`。
- 制作（Claude，2026-12-01）：在该提交的检出上执行 `zucai.cloud_feeds.restore_feeds` 得到 `zucai.db`，再执行
  `zucai.stats_rows.restore_rows`（从 Release 下载全部 106 个行分片与 330 份伤停整页回执；该函数自带的总行数与 snapshot 哈希校验通过：
  match_stats 348,230、match_events 3,120、match_lineups 12,887、match_injuries 104,224）。
  `feed_manifest.json`、`state/apif_fixture_index.jsonl`、`state/stats_rows_manifest.json`、`state/audit/injuries_ingest_audit.csv` 从该提交逐字节复制；
  `state/injuries_captures/` 是 restore_rows 装好的 330 份回执原件。数据库未裁剪（502,145,024 字节），没有 WAL/journal。
- 校验：用 #298 分支 `490903bd` 的 `zucai.t110_absence_replay.verify_bundle(..., pins=T110-absence-inputs.json)` 通过，
  返回 `database_sha256 = 9453a8137438552e10b20c1ec7ef4a2d6e019df253ce2146b3bf382dac44f27b`。
- 放在这里的原因：本会话没有创建 Release 的权限。回放完成后本目录随分支重置删除。

取用：

```sh
git fetch origin claude/festive-babbage-q3xbcy
git show FETCH_HEAD:handoff/t110/t110-input-a95c8618.tar.zst > t110-input-a95c8618.tar.zst
sha256sum t110-input-a95c8618.tar.zst
python -c "import zstandard as z,tarfile; tarfile.open(fileobj=z.ZstdDecompressor().stream_reader(open('t110-input-a95c8618.tar.zst','rb')),mode='r|').extractall('.')"
```
