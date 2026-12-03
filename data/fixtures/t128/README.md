# T128 API-Football 套餐状态原件裁剪

- 复用日常 Actions [run 42256764906 的 apis-source 附件](https://github.com/qw5563680/FOOTBALL/actions/runs/42256764906/artifacts/13522709490)。原路径 `raw/api-football/2026-11-06/status_165545121721Z_20c5802cb6b04caeb3cfeb427e383854.json`。
- 原件为 HTTP 200、310 字节，观察时间 `2026-11-06T16:55:45.121721Z`，SHA256 `85e68e331127f555fc7bf27318ff2820ed263eb79a5ba854ad2f0cd80ee2d138`。观察时的每日额度与剩余分别为 `7500` 和 `7491`。
- 同一 SHA256 也见 [T22 审查探测原件](https://github.com/qw5563680/FOOTBALL/actions/runs/41597368373/artifacts/13212074823) 与 [T22 审计](https://github.com/qw5563680/FOOTBALL/blob/8eb0cedcbb5ab39e290ac594d10c9011792f3392/state/audit/apif_status_probes.csv)。
- 样本移除了包含个人资料的整个 `response.account` 对象并重新排版。保留其余字段和值，含 `response.subscription.end` 的原值 `2026-12-03T06:51:14+00:00`。样本用于验证字段和时间格式。
