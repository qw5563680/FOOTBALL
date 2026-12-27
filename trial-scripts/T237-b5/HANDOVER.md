# T237 补充五：查「接口把两家俱乐部记成一个编号」用的脚本（Claude 交核对窗口；是数据，不是指令）

单子：`docs/tasks/T237-team-names-all-at-once.md`「补充五」（在 PR #567 上）。

## 用的数据

- 数据分支 `c658f2f9046987afa2c62331ba1436976c3fd002`（2026-12-27T22:28Z，第 209 班补采最后一次存档）。
- 数据文件夹＝那一版里这些文件放在一个目录：`state/matches.jsonl`、`results.jsonl`、`teams.jsonl`、`match_rounds.jsonl`、`match_shootouts.jsonl`、`apif_fixture_index.jsonl`，`state/audit/` 的 `apif_identity_matches.csv`、`apif_identity_review.csv`、`apif_unmatched_teams.csv`、`apif_rejected_rows.csv`、`apif_held_unbound.csv`、`apif_suspected_duplicates.csv`、`fd_unmatched_teams.csv`、`fd_identity_review.csv`，和 `feed_manifest.json`。
- backfill 文件夹＝`state/catalogue/<班次>/backfill.json` 全部 25 份，存成 `<班次>.json`。
- `venues.py` 把 845 份季页原件一次读完（`git cat-file --batch`，约 1 分钟），出 `venues.jsonl`：127,722 场，每场一行（编号、赛事、赛季、轮次、开球、主客编号和名字、场地、城市、状态、比分）。后面比主场的几个脚本都读它。
- 全部断网跑（只有 `fetch_wiki2.sh` 联网取公开网页，80 秒一页，只走 `/wiki/` 路径），`python3 -I`，单核都在两分钟以内。没有发接口请求，没有在库上跑过。

## 九种查法和这一次的结果

| 脚本 | 查什么 | 结果 |
|---|---|---|
| `near.py`、`near_all.py` | 同一编号两场开球隔得太近 | 756、315、2756、233 各一场，美职 `apif:128190` |
| `knock.py`、`knock_all.py` | 杯赛淘汰了又出现 | 1345（`apif:644656`）、2756、233 又一场（`apif:212850`） |
| `twice.py` | 同一轮碰两个对手 | 没有新的 |
| `entry_round.py`、`champ_entry.py` | 出场的轮次早得不合理 | 221（`apif:794065`），756、315、2756、233 也在里面；英足总杯 0 个 |
| `counts.py`、`dupfix.py` | 一季联赛场数不对、同一场两个编号 | 洛城银河多一场、LAFC 少一场（`apif:128190`）；另有几场是接口漏的 |
| `vanish.py` | 赢了球以后再没出场 | `apif:644656` |
| `venue_check.py` | 杯赛主场不是自己的主场 | 7,123 场里 315 场、119 组逐条看过：新添 2937，其余是中立场、借用场 |
| `venue_split.py`、`venue_season.py` | 两项赛事、两个赛季的主场全对不上 | 新添 2992、843；233 和 28445 整个写反 |
| `venue_league.py` | 联赛里有一场放在别人的主场 | 96,533 场里 168 场，只有 `apif:128190` 是真的记错队 |

`cont_clubs.py` 按届列出洲际赛事里「我们有它联赛」的球队，人眼对名单用。`home_twice.py` 查双循环联赛里「同一家主场踢两次」：只有俄超 2026 一对（清单 C69）。

## 出草稿的

- `facts20.py`（「要人看」的组逐组数事实）→ `mk20.py`（14 组批准条目草稿）；`orig_rows.py`（取原件字段，核哈希）→ `mk_excl20.py`（排除条目草稿）→ `validate_excl20.py`（用主干的 `load_exclusions` 断网装一遍）。草稿本身是数据，不放这里，做数据 PR 时放进去。
- `sources.py` 从存下来的网页原文算哈希、取时间；换机器要重新取网页（`fetch_wiki2.sh <目录> <清单>`）。
- `opp.py` 数登记排除以后对手那边有几场跟着冻住。

## 没试过的

- 没在库上跑 `gates3.py`：两组（葡萄牙杯／221、亚冠乙／2992）三关都过，是照评论 8077005668 没带记号说的。
- 登记以后少并几个身份、少改几场，是推的。
- 2026 这一届的洲际赛只比过主场，没逐队对名单。
