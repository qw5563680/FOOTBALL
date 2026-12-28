# 旧比赛配置的用途

`leagues.json` 不再作为比赛赛程、赛果采集的默认路由表；统一以
[`../league_map.json`](../league_map.json) 为准。这里保留原值用于旧版本兼容和离线回归，
不能在此添加新赛事来开启采集。

兼容调用仍可能通过旧 `LEAGUES` 常量显式读取本文件。技术接口授权与赛程赛果授权分别核对。
`test_legacy_provider_values_and_modes_remain_exact` 检查原有路由配置与注册表相同，
所有新增候选均保持禁止每日/回填。

## T139 / T197-2 赛季覆盖表

`season_coverage.json` 来自 2026-12-26 已归档的 API-Football `/leagues` 完整响应。
原件 SHA256 为 `3394199a4a1b37f41a0031464ee1f18b82f7371f305f0ed395896af1dfe79b3f`。
[原件](https://github.com/qw5563680/FOOTBALL/blob/47964b47275876b00438a114fc34be38fc8d1ec1/state/catalogue/51867779286-1/apif-raw.json)

每个已核实登记赛事的赛季只保留 `statistics`、`events`、`lineups`、`players`、`injuries`
五个供给标志。赛季起止日单列，供无索引的接口比赛核对所属赛季。归属有多个候选时由既有证据确认。
技术采集的入口还核对登记状态与导入范围。已有 19 个赛事的单场技术端点沿用原口径，
`stats_coverage.json` 里的 T30 实测拒采条件优先。伤停继续覆盖原 11 个赛事，并按赛季纳入目录明确提供的赛事。

同年重复记录取开始较早的一条并记录选择，起止倒置的季只保留供给标志。
仅对 `history_only` 赛事，目录标为 `current` 的季沿用上一年为真的供给标志。
第一步新增的 241 个赛事仍为 `technical=false`，覆盖标志不代表已授权采集。

在项目根目录用同一份原件依次生成登记表、待批类别和覆盖表。第一条命令还会列出第四步两班所需的 `leagues`。
这里只生成本地配置，不派探测或回填。

```bash
PYTHONPATH=src python scripts/generate-t197-domestic-leagues.py /path/to/apif-raw.json
PYTHONPATH=src python scripts/generate-apif-season-coverage.py /path/to/apif-raw.json
```

当前产物包含 323 个赛事、3,049 个赛季，其中 3,044 季有有效起止日。SHA256 为 `50419ce5db39814a70d09c407bb7d88ed9dc089a9e290914b3c6bc788ae88574`。
