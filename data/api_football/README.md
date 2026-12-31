# 旧比赛配置的用途

`leagues.json` 不再作为比赛赛程、赛果采集的默认路由表；统一以
[`../league_map.json`](../league_map.json) 为准。这里保留原值用于旧版本兼容和离线回归，
不能在此添加新赛事来开启采集。

兼容调用仍可能通过旧 `LEAGUES` 常量显式读取本文件。技术接口授权与赛程赛果授权分别核对。
`test_legacy_provider_values_and_modes_remain_exact` 检查原有路由配置与注册表相同，
所有新增候选均保持禁止每日/回填。

## T139 / T197-2 / T279 赛季覆盖表

`season_coverage.json` 按登记表的 `history_only` 分别读取两份已归档的 API-Football `/leagues` 完整响应。

| 赛事 | 目录原件 | 文件内的指纹字段 | 原件 SHA-256 |
| --- | --- | --- | --- |
| 原有 85 个，`history_only` 省略或为假 | [2026-11-14](https://github.com/qw5563680/FOOTBALL/blob/47964b47275876b00438a114fc34be38fc8d1ec1/state/catalogue/43562856462-1/apif-raw.json) | `source_sha256` | `173c44cd57bc04a0df30b56105dbe9ac077cdbb123e4e1145b7f620342f5d27a` |
| T197-2 新增 241 个、T279 新增 42 个，`history_only=true` | [2026-12-26](https://github.com/qw5563680/FOOTBALL/blob/47964b47275876b00438a114fc34be38fc8d1ec1/state/catalogue/51867779286-1/apif-raw.json) | `history_source_sha256` | `3394199a4a1b37f41a0031464ee1f18b82f7371f305f0ed395896af1dfe79b3f` |

每个已核实登记赛事的赛季只保留 `statistics`、`events`、`lineups`、`players`、`injuries`
五个供给标志。赛季起止日单列，供无索引的接口比赛核对所属赛季。归属有多个候选时由既有证据确认。
技术采集的入口还核对登记状态与范围。T256 在原有 19 个赛事上增加英冠 40、法乙 62、巴甲 71，
三个联赛只建索引并取技术明细，不导入赛程或比分。逐场端点沿用原有规则，
`stats_coverage.json` 的 T30 实测拒采条件优先。伤停保留原 11 个赛事，其他赛事按各季目录标记取。

同年重复记录取开始较早的一条并记录选择，起止倒置的季只保留供给标志。
仅对 `history_only` 赛事，目录标为 `current` 的季沿用上一年为真的供给标志。
这 283 个赛事都是 `technical=false`，覆盖标志不代表已授权采集。

在项目根目录运行下面三条命令。`FEEDS` 指向数据分支的本地副本。前两条用 12 月原件生成国内、国际赛事的登记和待批类别，
列出手动回填所需的 `leagues`。第三条按 11 月、12 月的顺序传入两份原件，重建覆盖表。
这里只生成本地配置，不派探测或回填。

```bash
PYTHONPATH=src python scripts/generate-t197-domestic-leagues.py "$FEEDS/state/catalogue/51867779286-1/apif-raw.json"
PYTHONPATH=src python scripts/generate-t279-international-competitions.py "$FEEDS/state/catalogue/51867779286-1/apif-raw.json"
PYTHONPATH=src python scripts/generate-apif-season-coverage.py "$FEEDS/state/catalogue/43562856462-1/apif-raw.json" "$FEEDS/state/catalogue/51867779286-1/apif-raw.json"
```

当前产物包含 368 个赛事、3,269 个赛季，其中 3,264 季有有效起止日。SHA-256 为 `edba685ef247088d0cb0be87d39569ea42c14a1006c555e8f24d329e2db0f585`。
