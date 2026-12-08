# T175 胜负彩定名离线样本

样本取自数据分支提交 `6916b1788f1dd6b0749f2425eab849213a7980b9`。两期的状态原件逐字节保留。球队、比赛和已有比分是同一提交的 JSONL 原行，按样本范围裁剪。已用 `archive_info` 校验并通过 `restore_feeds` 恢复。样本清单记录裁剪后的字节哈希，溯源文件同时记录 Git blob、原文件和裁剪文件的 SHA256。 [原归档](https://github.com/qw5563680/FOOTBALL/tree/6916b1788f1dd6b0749f2425eab849213a7980b9) · [溯源](provenance.json)

| 样本位置 | 保留范围 |
| --- | --- |
| `state/sfc/26181.json` | 完整状态。第 2 场亚拉腊对奈梅亨，第 10 场索菲亚列夫斯基对利勒斯特罗姆。体彩通知在 `issue.official_verification.official`。 [体彩通知](https://www.sporttery.cn/ctzc/zcgg/20261201/10057069.html) |
| `state/sfc/26171.json` | 完整状态。第 10 场 500 网编号 1009 的「利勒斯」已获批为库内「利勒斯特」，对应接口比赛 `apif:1636294`。归档保留的体彩通知把该队写作「利勒斯特罗姆」，见 `issue.official_verification.last_known_official`。 [体彩通知](https://www.sporttery.cn/ctzc/zcgg/20261117/10056629.html) · [简称批准](https://github.com/qw5563680/FOOTBALL/pull/242) |
| `state/matches.jsonl` | 第 26181 期第 2、10 场同赛事、同开球时刻的 18 场比赛，以及第 26171 期 13 场已关联比赛。保留 `apif:1636216` 与 `apif:1636284`。 |
| `state/teams.jsonl` | 上述比赛涉及的 36 支球队。亚拉腊和索菲亚列夫斯基分别对应临时身份 `apif:team:3683` 和 `apif:team:646`。其对手在欧罗巴的接口编号为 413 和 321。 |
| `state/results.jsonl`、`state/closing_odds.jsonl` | 上述比赛已有的 13 条比分，归档范围内的收盘赔率为 0 条。 |
| `api_football_aliases.json` | 不属于归档。接口球队对照表 `data/team_aliases/api_football.json` 的「欧罗巴」一节，取自主干提交 `5293e4c3720b4ba5715483592a7e3b482c6a6141`，即所有者批准亚拉腊、索菲亚列夫斯基之前的样子，25 条原样保留。测试用它出提案；仓库里现行的对照表每批准一队就会变，不能当样本。 |

以项目现有的队名规范化规则扫过原归档的 6,724 条球队记录，两个候选通知名均未与现有名字或别名重合。
