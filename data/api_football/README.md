# 旧比赛配置的用途

`leagues.json` 不再作为比赛赛程、赛果采集的默认路由表；统一以
[`../league_map.json`](../league_map.json) 为准。这里保留原值用于旧版本兼容和离线回归，
不能在此添加新赛事来开启采集。

兼容调用仍可能通过旧 `LEAGUES` 常量显式读取本文件。技术接口授权与赛程赛果授权分别核对。
`test_legacy_provider_values_and_modes_remain_exact` 检查原有路由配置与注册表相同，
所有新增候选均保持禁止每日/回填。

## T139 赛季覆盖表

`season_coverage.json` 来自 2026-11-14 已归档的 API-Football `/leagues` 完整响应。
原件 SHA256 为 `173c44cd57bc04a0df30b56105dbe9ac077cdbb123e4e1145b7f620342f5d27a`。
[原件](https://github.com/qw5563680/FOOTBALL/blob/c3f58d00/state/catalogue/43562856462-1/apif-raw.json)

每个已核实登记赛事的赛季只保留 `statistics`、`events`、`lineups`、`players`、`injuries`
五个供给标志。赛季起止日单列，供无索引的接口比赛核对所属赛季。归属有多个候选时由既有证据确认。
技术采集的入口还核对登记状态与范围。T256 在原有 19 个赛事上增加英冠 40、法乙 62、巴甲 71，
三个联赛只建索引并取技术明细，不导入赛程或比分。逐场端点沿用原有规则，
`stats_coverage.json` 的 T30 实测拒采条件优先。伤停保留原 11 个赛事，其他赛事按各季目录标记取。

从保存的原件离线生成表：

```bash
PYTHONPATH=src python scripts/generate-apif-season-coverage.py /path/to/apif-raw.json
```

当前产物包含 85 个赛事、886 个赛季，SHA256 为 `fe079f4afdb6872f1ac1d5cebde28408c3bea9e3a3178ffdebdc7fa63db018b5`。
