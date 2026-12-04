# T139 缺编号球员原件

从 [2026-11-10 技术数据归档](https://github.com/qw5563680/FOOTBALL/releases/download/stats-raw-202611/stats-raw-42798481499-1.zip) 裁出 API-Football 挪超 `1494796`（腓特烈斯塔对布兰）的两项材料。ZIP SHA256 为 `b13da4f0519fd8a3451278c2eb0c659879c1b354dc5bd31db4d9fb4f2eec8f51`。

- `lineups-1494796.json` 保留 `api-football/2026-11-10/stats-lineups_105207064279Z_3c4ecc25207044a8a3c69e4f67842ace.json` 成员的全部原始字节，SHA256 `6e7ae99502d84ea7b9e61b730b3eacedfe4b09714b348607212638e199312767`，采集时间 `2026-11-10T10:52:07.064279Z`。两队各 11 名首发和 8 名替补，主队替补 Chris Pondy（27 号）的 `id` 为 `null`。
- `fixture-1494796.json` 从 `api-football/2026-11-10/fixtures_104423710841Z_0f2683abbf9d4fdcab04937cbe7f36e7.json` 的 `response` 取出唯一一场并重新排版。原成员 SHA256 `3c29c8f301d3d9adea513dd8730607dd0d849691abc5dfd1c553ac7af0510dfd`，单场夹具 SHA256 `10babe3031e69102d42e54d4b56712c209748a15b0d62b3093b54a5800057398`。

缺编号首发、缺编号球员统计和异常结构用离线夹具变体测试。变体只用于验证解析行为。
