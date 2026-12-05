# T141 API-Football 人员数据探测样本

原件来自 2026-12-05 的既有探测运行 `47494080470-1`。只用这三个端点的公开足球数据。样本不含账户状态。

- [探测运行](https://github.com/qw5563680/FOOTBALL/actions/runs/47494080470)
- [Release 原件](https://github.com/qw5563680/FOOTBALL/releases/download/stats-raw-202612/stats-raw-47494080470-1.zip) SHA256 `801677e6ccdf233653d2e48f29fa694d5df92ebdf4dc09b16d48b03607bb8d6a`
- [探测审计](https://github.com/qw5563680/FOOTBALL/blob/179d4ca4/state/audit/apif_people_probes.csv)

下表中的原件路径都以 `api-football/2026-12-05/` 开头。裁剪保留字段原值和请求元数据，调整顶层 `results` 以匹配保留条数。

| 样本 | 裁剪 | 原件文件 | 原件 SHA256 | 样本 SHA256 |
| --- | --- | --- | --- | --- |
| `coachs-47.json` | 保留三名教练及其球队 47 的所有任期 | `people-coachs_082327375967Z_b6c6d91e2f654f2985bd672cff8a32eb.json` | `81a4b6ea04cde5d143ebd44afea782ba146996745a9c2364dc754d4f1d566889` | `cee75deb08a1d87a207e52c5ac19dad17722f786646f7761ca2bc1d63353a084` |
| `squads-47.json` | 保留当前名单前 3 名球员 | `people-players-squads_082339307081Z_75f48dfc6e31489e9b33d1253865a4b7.json` | `6bf52486861da6f83bf15848cb8733107ce49cb8242ab53400cac527ca3d4c46` | `748bcbe674809169700bcfd9d7501f9e7ea891eeae6d7d65087451ef58ef14e0` |
| `transfers-287.json` | 保留原数组第 46 名球员及其转会记录（含 1926 年日期） | `people-transfers_082523015825Z_4caf161028644576a30643864db7a7f9.json` | `3bc71f6c1af651f0929990e3b9d1a897f55e10b179735a07889317e1fca9568f` | `b1de2bbbe3ecb9ab26106dcf0da0d2a7f7d7ceb47c6e1e0efd5220d8b35b433a` |
| `transfers-47.json` | 保留原数组第 1、210、213 名球员及其转会记录（含为空的转出或转入编号） | `people-transfers_082333507823Z_566d9a13f07e4071a26e76a8f2b7543c.json` | `8a450fdfca57012aa7d749eb378dd615b18174fe418bfe771a8832c11df310ff` | `cc514a661d6a5bd280fcb4d4e36d7f3fa3489b6d67629af95a1a73e31d9b18a2` |
| `transfers-772.json` | 国家队空响应，原字节保留 | `people-transfers_082559606490Z_a27dd72dff3046abb07a1477834ca9f7.json` | `8b7c9f0aa92a18b01611407bec462849911e43f2b748cc1b965a38dfd879b30c` | `8b7c9f0aa92a18b01611407bec462849911e43f2b748cc1b965a38dfd879b30c` |
