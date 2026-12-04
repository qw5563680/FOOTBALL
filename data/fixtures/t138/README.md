# T138 额度异常离线原件

- `preincident-quota.json` 保留上限 7,500、已用 609 的原配额文件，SHA-256 `bcff452981d12ef53f74d5264dae936aa831ba07d19fa49dbea6a76361388ea3`。[归档](https://github.com/qw5563680/FOOTBALL/blob/74a3686192c02926e3a9c1c1f2db5056f770cdeb/state/api_football_quota.json)
- `incident-quota.json` 为北京时间 2026-12-03 16:40 归档的原配额文件，上限 100、剩余 99、已用 610，SHA-256 `ba093b466f0289d4d7f6518bf0cf9b7df75c06c1f4d91aeb86faa0a101e0c68a`，已对照归档清单。[原件](https://github.com/qw5563680/FOOTBALL/blob/9f5a7b798ab6aa129fb6e7b4514565d831c1e641/state/api_football_quota.json)
- `incident-status.json` 及 `.meta.json` 见第 359 班归档的 `status_083244693631Z_95dcdd3b16dc4704aacdba9f120c7345.json` 和对应回执。HTTP 200 正文报告额度错误，头部报告 100/99。正文 SHA-256 `dc1803eb4c2c75eedba966401642e4d7e5fec64933ad4aecc34ebc31546ed658`，回执 SHA-256 `62470945b57b03f27b89f4a539a584bdd50d6dcf892e728b5a11d1306e251c36`。[运行附件](https://github.com/qw5563680/FOOTBALL/actions/runs/47067161203/artifacts/15701155588)
- 复核成功与继续小额的响应均为构造样本。测试用已脱敏的 [T128 成功响应](../t128/apif-status-expiry.redacted.json) 作结构样本，改写次数、套餐和到期日。故障原件和配额文件保持原字节。
