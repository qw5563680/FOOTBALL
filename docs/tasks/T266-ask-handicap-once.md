# T266 问一次接口：有没有让球盘的价

来源：所有者 2026-12-29 04:51:48（打字，经足球项目频道带来，服务器原样抄件）：「可以去问接口有没有亚盘」。
答的是频道讲的这一步：先去问十次左右，看付费的接口有没有让球盘的价；不另花钱，每天的预测一点不动。**点头的只有这一次探测**，后面要不要每天存、怎么用，另外问。

它接着 [T71](T71-market-reference-three-columns.md) 留下的那一条：第 16 行「亚洲让球、大小球的公司赔率：尚未取得，需验证现有套餐是否提供」，第 70 行「由审查者先探测」。一直没问过。
整件事的来龙去脉在 [#228 评论 8163857902](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8163857902) 。

**它帮我们比赔率多知道什么**：什么都不加。只是去问一句「有没有」。

分支 `codex/T266-ask-handicap-once`；PR 标题 `【AI交接】T266: 问一次接口有没有让球盘`。

## 现状（主干 `344f80f0`）

- 程序里没有一处问过接口的赔率。T10 第 43 行写着「不抓赔率端点（`/odds`）」，那是当时每天采集的规矩，本单不改它：问一次就完，不接进每天。
- 12-26 那份赛事目录（`state/catalogue/51867779286-1/`）里，1,254 个有本赛季的赛事，247 个标了「有赔率」。没说有没有让球，也没说是哪几家公司。
- 接口的说明页从开发环境打不开（12-29 试过一次，要过人机验证，没绕）。搜到的官方说明写着「开赛前 1 到 14 天给赛前赔率」；「只留 7 天」只在同一家公司另一种运动的说明里见过，不能当数。
  所以下面端点和字段的样子是照说明写的，**需验证**，等真回答。
- 探测的路是现成的：`operation=probe` 加 `probe_kind`，只在主干、GitHub 托管机上跑，原件进本次运行的附件（90 天），搬家流程过两天自己存进长期库。加一种要改流程文件第 29、194、207、217–223 行和第 361 行前后，还有 `src/zucai/cloud_feeds.py` 的四处。

## 范围

加一种 `probe_kind`：`odds`。新模块 `src/zucai/cloud_odds_probe.py`，流程文件和 `cloud_feeds.py` 各接上。

1. **问什么，写死，最多 15 次。** 两次之间照旧隔 6.1 秒；每次发送以前，当天至少要给每天的采集留 1,000 次，不够就停。

   | 第几次 | 问 | 为了知道 |
   | --- | --- | --- |
   | 1 | `odds/bets` | 玩法表里有没有名字带「Asian Handicap」的，编号是多少 |
   | 2 | `odds/bookmakers` | 一共登记了哪几家公司 |
   | 3 | `odds?date=<明天>&bet=<编号>` | 明天的比赛：哪些赛事、哪几家有价、盘口怎么写、一天几页 |
   | 4—8 | 同一问，日期换成过去第 1、3、6、8、15 天 | 踢完以后留几天 |
   | 9—10 | `odds/mapping` 头页、末页 | 接口说自己有赔率的比赛一共多少、从哪天到哪天 |
   | 11—15 | 明天那一天的第 2 页往后 | 多看几个赛事 |

   日期照 UTC。玩法表里带「Asian Handicap」的有好几种时，问名字最短的那一种（整场的；上半场、单队的名字更长），一样长取编号小的。一种都没有，第 3 到 8 次和 11 到 15 次就不问。
2. **问不成的怎么办。** 一次被拒、出错，或者回答的样子和预想的不同：原件照存，写下原因，接着问下一样，不重问。额度不够留 1,000 次了，剩下的都不问。
3. **存在哪里。** 原件进 `data/raw`，小结进 `data/state/odds_probe.json`，两样都只在本次运行的附件里。数据分支只改额度文件 `state/api_football_quota.json`。
   小结和日志只写哪几家、哪些赛事（各几场）、盘口的写法、一天几页，**不抄价钱**；价钱只在原件里。
4. **说人话。** 运行页的摘要直接写：玩法表里有没有让球盘；问到几场、几场有；哪几家有；哪些赛事有；每一天几页几场；没问成的是哪几样、为什么。玩法表没问成时写「还不知道」，不能写成「没有」。
5. **谁能派。** 只有主干上、GitHub 托管机、手动 `operation=probe`、`options={"probe_kind":"odds"}`，赛事和年份留空；多带一个参数就拒绝，拒绝发生在采集以前。
6. **文档。** `docs/DATA_SOURCES.md` 加「接口让球盘」一节，写明是没核实的样子；`README.md` 加一行用法。

## 不做

- 不每天问，不接进 `daily`、`apis` 和补采；不建表，不写比赛库，不写任何模型读得到的文件。
- **赔率不进球队模型**的输入、先验、校准或选参，这条红线不动；本单也不拿它和预测比。
- 不买东西，不换套餐，不加别的来源；不顺手问大小球（玩法表的原件里看得到有没有）。
- 不改额度的算法，不改每天各步的先后。
- 不做「问清有以后怎么存」，那是另一张单子，等所有者看了答案再说。

## 看到什么算什么（先写死）

| 看到 | 就说 |
| --- | --- |
| 玩法表里有，明天或过去某天真有公司给价 | 有。写哪几家、哪些赛事、各几场 |
| 玩法表里有，几天里一场价都没有 | 有这个名目，没拿到价；不能算有 |
| 玩法表里没有 | 没有，这条路到这里为止 |
| 玩法表没问成 | 还不知道。隔一天再派一趟，还是这 15 次；两趟都没问成就停下来告诉所有者 |
| 过去第 6 天有、第 8 天没有 | 踢完以后留六到七天；别的照样写成「第几天还有、第几天没有」，不写猜的整数 |
| 第 15 天还有 | 至少留 15 天，到底多久不知道 |
| 某一天问成了，可那天本来就没有几场球 | 写明那天几场，不拿它说「没留」 |

## 验收标准

**甲、离线（Codex 交审时贴结果）**

1. 造的回答走一遍：一共 15 问，先后和参数跟上面的表逐项一样；明天那天只有几页时，读完末页就停，不多问。
2. 玩法表里没有让球盘：不问任何比赛，最多问 4 次（`odds/mapping` 只有一页时 3 次）；玩法表没问成：也不问比赛，摘要写「还不知道」。
3. 某一天被拒（HTTP 出错、`errors` 非空、没有页数、缺字段、价钱那一栏是文字）：别的照问，那天写明原因，原件都在。
4. 额度只够留 1,000 次时，一次都不问。
5. 小结、日志、摘要里没有一个价钱；数据分支除额度文件和总清单外逐字节不变。
6. 非主干、非托管机、非 `probe`、多带参数、带了赛事或年份：都在发请求以前拒绝。
7. 别的 `probe_kind` 的行为不变：碰到 `probe_kind` 的老测试一条不改、全过。`pytest -q` 全绿，`ruff check src tests`、`ruff format --check src tests` 通过。

**乙、合并以后**

1. 不用合并前核对（每天那条链一行都不走到），不派确认运行。
2. 核对窗口挑队列空着的时候派一次，盯到跑完，把运行编号贴在本单的 PR 上。预计几分钟，占一会儿写锁。
3. Claude 打开附件，对着原件把四件事写清楚：有没有、哪几家、哪些赛事、老的留几天；写在 PR 上，再请频道讲给所有者。`docs/DATA_SOURCES.md` 那一节照真回答改好，跟下一张单子一起交。
4. 发回执。

## 怎么交

- 所有者已经点头，随时可以开工，不等别的单子。
- **要改流程文件，DeepSeek 合不了：审查通过以后，由所有者自己点 Merge。**
- 能整个退：退回以后只剩一份附件和长期库里的原件，没有程序读它们。
- 和别的单子碰同一个文件的地方：`football-feeds.yml` 有 T225-1（还没开工，改别的步骤）；`cloud_feeds.py` 有 #577（第 831 行前后）、T75-2（第 141–150、861–869 行）、#388；`README.md`、`docs/DATA_SOURCES.md` 多张单子都改。各在各的段落，后合的一张先把主干合进来。

## 以后要补

- 答案出来以后，`docs/DATA_SOURCES.md` 那一节和 T71 第 16 行的「尚未取得」照实改。
- 每次扣几次额度：额度头存在每份原件旁边的 `.meta.json` 里，验收时顺手数一遍。

## 附一：写单时试过的

全部断网，用造的回答，在主干 `344f80f0` 上：新测试 23 条全过；碰到 `probe_kind` 的 15 个老测试文件和 `tests/test_artifact_originals.py` 一共 579 条全过；`ruff` 两样都过。
故意改坏 24 处，24 处都拦住。没跑全量测试；真回答长什么样，一点都不知道。

## 附二：参考改法

从主干 `344f80f0` 起，`git apply` 贴得上。照它做、改得更简单都行，验收看行为。SHA256 `a87f53911b831ea5abf5cb36daf699063f9547cbc1349d51dd6b505c4de6ba30`，350 行。

```diff
diff --git a/.github/workflows/football-feeds.yml b/.github/workflows/football-feeds.yml
index 3b12e1e..6b8c7dd 100644
--- a/.github/workflows/football-feeds.yml
+++ b/.github/workflows/football-feeds.yml
@@ -26,7 +26,7 @@ on:
         type: string
         default: ''
       options:
-        description: 'JSON 选项：trial 用 {"version":"t164-pre"} 指定版本；from_season、to_season、probe_kind（seasons/leagues/stats/catalogue/jc-catalogue/jc-kickoffs/jc-supplement/okooo-sfc/backup-sources/sfc-draws/team-countries/people/fixture-batch/season-pages/standings；默认 seasons）、catalogue（backfill 按目录赛季，默认 false）、max_requests（jc-kickoffs 默认5，先导后可扩量；season-pages 为 1–1000，默认 300；standings 为 1–200，默认 200）、per_scope（默认 1）、slot（默认 auto；daily 固定 auto）、canonical_approvals（reconcile 且 leagues 为空时应用批准创建）、identity_evidence（reconcile 且 leagues 为赛事编号时离线生成开启证据并跑开启检查）；candidate-review 仅接受 {"plan":"data/jc_candidate_reviews/<file>.json"}；web-research 的 T70 单场试跑使用 web_research_max_cost，T109 用 mode: facts、max_matches（至多 10）和 facts_max_cost。scoreboard 可指定 weekly_end（周五日期）及 weekly_reissue（默认 false）'
+        description: 'JSON 选项：trial 用 {"version":"t164-pre"} 指定版本；from_season、to_season、probe_kind（seasons/leagues/stats/catalogue/jc-catalogue/jc-kickoffs/jc-supplement/okooo-sfc/backup-sources/sfc-draws/team-countries/people/fixture-batch/odds/season-pages/standings；默认 seasons）、catalogue（backfill 按目录赛季，默认 false）、max_requests（jc-kickoffs 默认5，先导后可扩量；season-pages 为 1–1000，默认 300；standings 为 1–200，默认 200）、per_scope（默认 1）、slot（默认 auto；daily 固定 auto）、canonical_approvals（reconcile 且 leagues 为空时应用批准创建）、identity_evidence（reconcile 且 leagues 为赛事编号时离线生成开启证据并跑开启检查）；candidate-review 仅接受 {"plan":"data/jc_candidate_reviews/<file>.json"}；web-research 的 T70 单场试跑使用 web_research_max_cost，T109 用 mode: facts、max_matches（至多 10）和 facts_max_cost。scoreboard 可指定 weekly_end（周五日期）及 weekly_reissue（默认 false）'
         type: string
         default: '{}'
       endpoints:
@@ -191,7 +191,7 @@ jobs:
           path: cloud-data
           fetch-depth: 0
       - name: Validate dispatch options before collection
-        if: ${{ github.event_name == 'workflow_dispatch' && (inputs.operation != 'daily' || fromJSON(inputs.options || '{}').probe_kind == 'people' || fromJSON(inputs.options || '{}').probe_kind == 'fixture-batch' || fromJSON(inputs.options || '{}').probe_kind == 'season-pages' || fromJSON(inputs.options || '{}').probe_kind == 'standings') }}
+        if: ${{ github.event_name == 'workflow_dispatch' && (inputs.operation != 'daily' || fromJSON(inputs.options || '{}').probe_kind == 'people' || fromJSON(inputs.options || '{}').probe_kind == 'fixture-batch' || fromJSON(inputs.options || '{}').probe_kind == 'odds' || fromJSON(inputs.options || '{}').probe_kind == 'season-pages' || fromJSON(inputs.options || '{}').probe_kind == 'standings') }}
         env:
           DISPATCH_OPTIONS: ${{ inputs.options }}
           LEAGUES: ${{ inputs.leagues }}
@@ -204,7 +204,7 @@ jobs:
           allowed = {"from_season", "to_season", "probe_kind", "per_scope", "slot", "catalogue", "max_requests", "canonical_approvals", "identity_evidence"}
           if not isinstance(options, dict) or set(options) - allowed:
               raise SystemExit("options must be an object containing only from_season, to_season, probe_kind, per_scope, slot, catalogue, max_requests, canonical_approvals, identity_evidence")
-          if options.get("probe_kind", "seasons") not in {"seasons", "leagues", "stats", "catalogue", "jc-catalogue", "jc-kickoffs", "jc-supplement", "team-countries", "people", "fixture-batch", "season-pages", "standings"}:
+          if options.get("probe_kind", "seasons") not in {"seasons", "leagues", "stats", "catalogue", "jc-catalogue", "jc-kickoffs", "jc-supplement", "team-countries", "people", "fixture-batch", "odds", "season-pages", "standings"}:
               raise SystemExit("invalid probe_kind")
           if options.get("probe_kind") == "team-countries" and set(options) != {"probe_kind"}:
               raise SystemExit("team-countries only accepts probe_kind")
@@ -214,13 +214,13 @@ jobs:
               or os.environ.get("LEAGUES") or os.environ.get("SEASONS")
           ):
               raise SystemExit("people only accepts probe_kind in operation=probe, without leagues or seasons")
-          if options.get("probe_kind") == "fixture-batch" and (
+          if options.get("probe_kind") in {"fixture-batch", "odds"} and (
               os.environ.get("ZUCAI_OPERATION") != "probe"
               or os.environ.get("GITHUB_REF_NAME") != "main"
               or set(options) != {"probe_kind"}
               or os.environ.get("LEAGUES") or os.environ.get("SEASONS")
           ):
-              raise SystemExit("fixture-batch only accepts probe_kind on main in operation=probe, without leagues or seasons")
+              raise SystemExit(options["probe_kind"] + " only accepts probe_kind on main in operation=probe, without leagues or seasons")
           if options.get("probe_kind") == "standings":
               if (
                   os.environ.get("ZUCAI_OPERATION") != "probe"
@@ -359,6 +359,8 @@ jobs:
             args=(--probe-kind people)
           elif [[ "$PROBE_KIND" == fixture-batch ]]; then
             args=(--probe-kind fixture-batch)
+          elif [[ "$PROBE_KIND" == odds ]]; then
+            args=(--probe-kind odds)
           elif [[ "$PROBE_KIND" == team-countries ]]; then
             if [[ -n "$PROBE_LEAGUES" || -n "$PROBE_SEASONS" ]]; then
               echo "team-countries uses the current season of leagues 3 and 848"
diff --git a/README.md b/README.md
index 615fd9d..cb04b83 100644
--- a/README.md
+++ b/README.md
@@ -519,6 +519,7 @@ python -m zucai.market_blend_reestimate --archive <计分归档副本> --out <
 `download_policy.scope` 可从 `related` 改为 `all`，但仍只能下载已核准映射。
 
 - [接口积分榜探路](docs/DATA_SOURCES.md#接口积分榜)由审查者在主干手动选 `operation=probe`、`options={"probe_kind":"standings","max_requests":200}`，赛事和年份留空。再次触发只取未存上、校验不符或临时出错的季，逐季结果见数据分支 `state/audit/standings_probe.json`。
+- [问一次接口有没有让球盘](docs/DATA_SOURCES.md#接口让球盘)由审查者在主干手动选 `operation=probe`、`options={"probe_kind":"odds"}`，赛事和年份留空。最多问 15 次，答案在运行摘要和本次附件里，不进数据分支。
 - Actions `operation=probe options={"probe_kind":"catalogue"}`：hosted runner 各请求一次 APIF `/leagues` 与 FDORG `/competitions`，不请求 `/status`、不导入比赛；FD使用核实DIV静态清单。
 - `operation=probe options={"probe_kind":"jc-catalogue"}`：自托管运行器枚举过去12完整北京时间月的逐日分页，汇总真实 `leagueId` /名称/场数；与90行来源名称精确对照，缺失或歧义交所有者决定。只列赛事，不导入赛果，不请求比分头信息。
 - `operation=probe options={"probe_kind":"jc-supplement","max_requests":5}`：同一自托管运行器与所有者本机代理，取回并归档「普查结束次日」到「触发时北京日期前一天」每天的官方按日页面到 `state/catalogue/supplement/jc/`；只归档原始页面与元数据，不导入比赛、不改开启检查规则。仅跳过分页完整且全部结算的日子；分页不全或未结算的日子不发布新页面，下次重取；旧页在新一天全部结算后移入 `supplement/superseded/<运行编号>/` 留底；到请求上限即停并在摘要写明还差哪几天及原因。
diff --git a/docs/DATA_SOURCES.md b/docs/DATA_SOURCES.md
index eb3ce96..96843fe 100644
--- a/docs/DATA_SOURCES.md
+++ b/docs/DATA_SOURCES.md
@@ -1094,6 +1094,18 @@ T20 已随 main `171f41a` 合入本分支；`backfill --source apif` 复用其
 下次手动探路时与未取到、未存上或校验不符的季一起排队，逐季最多重取一次，计入本班 `max_requests`。
 旧原件留在原班的长期附件中。
 
+### 接口让球盘
+
+**只问一次（T266），没有接入。** 审查者在主干手动选 `operation=probe`、`options={"probe_kind":"odds"}`，
+赛事和年份留空。沿用本节已有的 robots.txt 访问记录（HTTP 403）和 6.1 秒请求间隔，最多 15 次，
+每次发送前至少给每天的采集留 1,000 次。依次问 `odds/bets`（玩法表）、`odds/bookmakers`（公司表）、
+明天和过去第 1、3、6、8、15 天的 `odds?date=<UTC 日期>&bet=<让球盘编号>`、`odds/mapping` 的头页和末页，
+剩下的次数把明天那一天往后翻。玩法表里没有名字带「Asian Handicap」的，就不问比赛。
+
+原件和小结 `state/odds_probe.json` 只在本次运行的附件里（原件以后由搬家流程存进长期库），
+数据分支只改额度文件，不写比赛库，模型和每天的采集都读不到。小结只记哪几家、哪些赛事、盘口的写法和页数，不抄价钱。
+字段的样子照接口说明写，离线测试全是造的回答。真实的字段、公司、赛事和保留天数等第一次真实运行后回填。
+
 ### 批量逐场技术数据探测（T164-1，运行 397）
 
 `fixtures?ids=<id1>-<id2>-…` 每次最多 20 个编号。审查者从 main 以 `operation=probe` 和
diff --git a/src/zucai/cloud_feeds.py b/src/zucai/cloud_feeds.py
index 96bbd51..65a06c8 100644
--- a/src/zucai/cloud_feeds.py
+++ b/src/zucai/cloud_feeds.py
@@ -1052,6 +1052,7 @@ def main():
             "standings",
             "people",
             "fixture-batch",
+            "odds",
         ),
         help="仅 probe：赛季权限、桥接元数据、球队资料、技术数据或积分榜",
     )
@@ -1201,6 +1202,7 @@ def main():
         "standings",
         "people",
         "fixture-batch",
+        "odds",
     }:
         from zucai.cloud_probe import require_probe_actions
 
@@ -1223,6 +1225,8 @@ def main():
                 parser.error("people probe 仅支持 APIF 的固定十二类球队，无需指定范围")
             if args.probe_kind == "fixture-batch":
                 parser.error("fixture-batch probe 使用固定比赛样本，无需指定范围")
+            if args.probe_kind == "odds":
+                parser.error("odds probe 只问固定的几天，无需指定范围")
             parser.error("球队国家探测仅支持 APIF 的欧罗巴、欧协联当前赛季，无需指定范围")
     elif args.command in {"probe", "identity"}:
         from zucai.cloud_probe import probe_scopes, require_probe_actions
@@ -1304,6 +1308,13 @@ def main():
             parser.error("fixture-batch probe 须在全新隔离目录中运行")
         archive_fixture_batch_probe(archive, target, args.run_id)
         return
+    if args.command == "probe" and args.probe_kind == "odds":
+        from zucai.cloud_odds_probe import archive_odds_probe
+
+        if target.exists() or target.parent != Path("data").resolve():
+            parser.error("odds probe 须在全新隔离目录中运行")
+        archive_odds_probe(archive, target, args.run_id)
+        return
     if args.command == "probe" and args.probe_kind == "people":
         from zucai.cloud_people_probe import archive_people_probe
 
diff --git a/src/zucai/cloud_odds_probe.py b/src/zucai/cloud_odds_probe.py
new file mode 100644
index 0000000..85943c8
--- /dev/null
+++ b/src/zucai/cloud_odds_probe.py
@@ -0,0 +1,210 @@
+"""T266: ask once which handicap prices the provider offers. No price enters a database."""
+
+import html
+import json
+import logging
+import os
+import re
+from collections import Counter
+from datetime import UTC, datetime, timedelta
+from pathlib import Path
+from urllib.parse import urlencode
+
+from zucai.cloud_apis import failure_reason
+from zucai.cloud_probe import require_probe_actions
+from zucai.cloud_season_pages_probe import QUOTA, RESERVE, _publish
+from zucai.sources.api_football import API, ApiFootball
+from zucai.sources.apif_quota import QuotaExceeded
+from zucai.sources.base import RawStore, _atomic_write
+
+LOG = logging.getLogger(__name__)
+# Kept with the originals in the run's artifact. The data branch never receives it.
+REPORT = "state/odds_probe.json"
+MAX_REQUESTS = 15
+AHEAD, BEHIND = 1, (1, 3, 6, 8, 15)
+HANDICAP = re.compile(r"\basian handicap\b", re.I)
+
+
+def _rows(document, endpoint):
+    if not isinstance(document, dict) or document.get("get") != endpoint:
+        raise ValueError("响应 get 与端点不符")
+    if document.get("errors") not in ([], {}):
+        raise ValueError("响应 errors 非空或缺失")
+    return document["response"], document["paging"]["total"]
+
+
+def _names(rows):
+    return {row["id"]: row["name"] for row in rows}
+
+
+def _listed(rows):
+    days = sorted(row["fixture"]["date"][:10] for row in rows)
+    return dict(
+        matches=len(rows),
+        leagues=len({row["league"]["id"] for row in rows}),
+        first=days[0] if days else None,
+        last=days[-1] if days else None,
+    )
+
+
+def _quoted(row, bet):
+    """One match: who quotes the handicap and which lines. Prices stay in the original."""
+    league, fixture = row["league"], row["fixture"]
+    lines = {
+        book["name"]: [
+            " ".join(str(value[key]) for key in ("value", "handicap") if value.get(key) is not None)
+            for offer in book["bets"]
+            if offer["id"] == bet
+            for value in offer["values"]
+        ]
+        for book in row["bookmakers"]
+    }
+    return dict(
+        fixture=fixture["id"],
+        kickoff=fixture["date"],
+        league=[league["id"], league["country"], league["name"], league["season"]],
+        update=row["update"],
+        lines={name: labels for name, labels in lines.items() if labels},
+    )
+
+
+class _Questions:
+    """At most MAX_REQUESTS; a refusal or an unknown layout keeps its original and moves on."""
+
+    def __init__(self, client):
+        self.client, self.asked, self.stopped = client, [], None
+
+    def ask(self, endpoint, read, **parameters):
+        if self.stopped or self.client.request_count >= MAX_REQUESTS:
+            return None, 0
+        item = dict(endpoint=endpoint, parameters=parameters, outcome="error", reason=None)
+        self.asked.append(item)
+        self.client.pages.clear()
+        answer = None, 0
+        try:
+            url = f"{API}/{endpoint}" + (f"?{urlencode(parameters)}" if parameters else "")
+            path = self.client._request(url, name="odds-probe", remaining_after=RESERVE)
+            rows, pages = _rows(json.loads(path.read_bytes()), endpoint)
+            answer = read(rows), pages
+            item.update(outcome="ok", results=len(rows), pages=pages)
+        except QuotaExceeded as exc:
+            item["reason"] = self.stopped = failure_reason(exc)
+        except (KeyError, TypeError, AttributeError) as exc:
+            item["reason"] = f"条目和预想的样子不同（{type(exc).__name__}），原件已留"
+        except (OSError, ValueError) as exc:
+            item["reason"] = failure_reason(exc)
+        if self.client.pages:
+            meta = self.client.store.load_metadata(self.client.pages[-1])
+            item.update(http=meta["status_code"], raw_sha256=meta["sha256"])
+        return answer
+
+
+def collect(client, now):
+    asking = _Questions(client)
+    kinds, _ = asking.ask("odds/bets", _names)
+    books, _ = asking.ask("odds/bookmakers", _names)
+    handicaps = {key: name for key, name in (kinds or {}).items() if HANDICAP.search(str(name))}
+    # The full-match line has the shortest name; half-time and team variants add words.
+    bet = min(handicaps, key=lambda key: (len(handicaps[key]), key), default=None)
+    days = {}
+
+    def ask_day(offset, page=1):
+        day = (now + timedelta(days=offset)).date().isoformat()
+        more = dict(page=page) if page > 1 else {}
+        found, pages = asking.ask(
+            "odds", lambda rows: [_quoted(row, bet) for row in rows], date=day, bet=bet, **more
+        )
+        if found is not None:
+            item = days.setdefault(day, dict(pages=pages, read=0, matches=[]))
+            item["read"] += 1
+            item["matches"] += found
+        return pages
+
+    ahead = ask_day(AHEAD) if bet is not None else 0
+    if bet is not None:
+        for offset in BEHIND:
+            ask_day(-offset)
+    first, pages = asking.ask("odds/mapping", _listed)
+    last = asking.ask("odds/mapping", _listed, page=pages)[0] if pages > 1 else None
+    for page in range(2, ahead + 1):
+        ask_day(AHEAD, page)
+    return dict(
+        requests=client.request_count,
+        stopped=asking.stopped,
+        kinds_known=kinds is not None,
+        bookmakers=books,
+        handicaps=handicaps,
+        bet=bet,
+        days=dict(sorted(days.items())),
+        mapping=dict(pages=pages, first=first, last=last),
+        questions=asking.asked,
+    )
+
+
+def _counted(counter):
+    return "、".join(f"{name} {count}" for name, count in counter.most_common()) or "没有"
+
+
+def summary_lines(report):
+    """Whether, whose, which competitions, and how long: one plain line for each."""
+    failed = [item for item in report["questions"] if item["outcome"] != "ok"]
+    yield f"问了 {report['requests']} 次，没问成 {len(failed)} 次。"
+    if report["bet"] is None:
+        known = report["kinds_known"]
+        yield "玩法表里没有亚洲让球盘。" if known else "玩法表没问成，有没有让球盘还不知道。"
+    else:
+        kinds = "、".join(f"{name}（{key}）" for key, name in report["handicaps"].items())
+        yield f"玩法表里的亚洲让球盘：{kinds}；这次问的是 {report['bet']}。"
+        found = [match for day in report["days"].values() for match in day["matches"]]
+        priced = [match for match in found if match["lines"]]
+        yield f"问到 {len(found)} 场，有让球盘的 {len(priced)} 场。"
+        yield "哪几家有（场数）：" + _counted(Counter(name for m in priced for name in m["lines"]))
+        names = ("{1} {2}（{0}）".format(*match["league"]) for match in priced)
+        yield "哪些赛事有（场数）：" + _counted(Counter(names))
+        for day, item in report["days"].items():
+            count = len(item["matches"])
+            yield f"{day} 的比赛：共 {item['pages']} 页，读了 {item['read']} 页、{count} 场。"
+        for match in priced[:1]:
+            name, labels = next(iter(match["lines"].items()))
+            yield f"盘口的写法（{name}，不带价）：" + "、".join(labels[:12])
+    mapping = report["mapping"]
+    yield f"有赔率的比赛清单共 {mapping['pages']} 页：{mapping['first']}……{mapping['last']}"
+    yield f"登记的公司 {len(report['bookmakers'] or {})} 家。"
+    for item in failed:
+        yield f"没问成：{item['endpoint']} {item['parameters']}：{item['reason']}"
+
+
+def archive_odds_probe(archive, target, run_id):
+    from zucai.cloud_feeds import CATALOGUE_RUN_ID, MANIFEST, archive_info
+
+    require_probe_actions()
+    if (
+        os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
+        or os.environ.get("ZUCAI_OPERATION") != "probe"
+        or os.environ.get("GITHUB_REF") != "refs/heads/main"
+    ):
+        raise ValueError("odds 探测仅允许主干 github-hosted Actions 手动 operation=probe")
+    if not re.fullmatch(CATALOGUE_RUN_ID, run_id):
+        raise ValueError("odds 探测的运行编号无效")
+    root = target.resolve().parent
+    if target.exists() or (root / "state").exists():
+        raise ValueError("odds 探测须在新的隔离目录中运行")
+    before = (archive / MANIFEST).read_bytes()
+    meta = archive_info(archive)
+    (root / "state").mkdir(parents=True)
+    if QUOTA in meta["files"]:
+        _atomic_write(root / QUOTA, (archive / QUOTA).read_bytes())
+    client = ApiFootball(store=RawStore(root / "raw"), quota_path=root / QUOTA)
+    with client.session:
+        report = dict(run_id=run_id, **collect(client, datetime.now(UTC)))
+    content = json.dumps(report, ensure_ascii=False, indent=1) + "\n"
+    _atomic_write(root / REPORT, content.encode("utf-8"))
+    _publish(archive, root, meta, before, [QUOTA])
+    lines = list(summary_lines(report))
+    for line in lines:
+        LOG.info("%s", line)
+    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
+        with Path(path).open("a", encoding="utf-8") as output:
+            output.write("### 问一次接口：有没有让球盘\n\n<pre>\n")
+            output.write(html.escape("\n".join(lines), quote=False) + "\n</pre>\n")
+    return report
```

## 附三：参考测试 `tests/test_t266_odds_probe.py`

SHA256 `eb2be7b9485e90a996cee253e3f9bc65cffe648346300493ffc3ce8dfae35c84`，354 行。

```python
"""T266：一轮问赔率。回答全是照文档的样子造的，没有一条真报价，禁止真实请求。"""

import json
import os
import re
import subprocess
import sys
import textwrap
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qsl, urlsplit

import pytest
import responses

from zucai import cloud_odds_probe as probe
from zucai.cloud_feeds import export_feeds, main
from zucai.db import get_engine, init_db

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/football-feeds.yml"
KINDS = {
    1: "Match Winner",
    4: "Asian Handicap",
    9: "Handicap Result",
    19: "Asian Handicap First Half",
}


def day(offset):
    return (datetime.now(UTC) + timedelta(days=offset)).date().isoformat()


def named(names):
    return [dict(id=key, name=name) for key, name in names.items()]


def quote(fixture, at, books=("甲公司", "乙公司")):
    # Two layouts of the same line: inside the text, or in a field of its own.
    values = {
        "甲公司": [dict(value="Home -0.5", odd="1.93"), dict(value="Away -0.5", odd="1.97")],
        "乙公司": [dict(value=side, handicap="-0.5", odd="1.93") for side in ("Home", "Away")],
    }
    other = dict(id=1, name="Match Winner", values=[dict(value="Home", odd="2.10")])
    return dict(
        league=dict(id=39, name="Premier League", country="England", season=2026),
        fixture=dict(id=fixture, date=f"{at}T15:00:00+00:00"),
        update=f"{at}T03:00:00+00:00",
        bookmakers=[
            dict(id=n, name=name, bets=[other, dict(id=4, name="", values=values.get(name, []))])
            for n, name in enumerate(books, 1)
        ],
    )


def offered(endpoint, asked):
    """Nine pages tomorrow, one page for the last six days, nothing older."""
    page = int(asked.get("page", 1))
    if endpoint == "odds/bets":
        return named(KINDS), 1
    if endpoint == "odds/bookmakers":
        return named({1: "甲公司", 2: "乙公司", 3: "丙公司"}), 1
    if endpoint == "odds/mapping":
        return [quote(500 + page, day(page))], 7
    if asked["date"] == day(1):
        return [quote(page, day(1))], 9
    if asked["date"] in {day(-1), day(-3), day(-6)}:
        return [quote(100, asked["date"], ("甲公司",)), quote(101, asked["date"], ("丙公司",))], 1
    return [], 0


@pytest.fixture
def env(tmp_path, monkeypatch):
    summary = tmp_path / "summary"
    for key, value in dict(
        GITHUB_ACTIONS="true",
        GITHUB_EVENT_NAME="workflow_dispatch",
        RUNNER_ENVIRONMENT="github-hosted",
        GITHUB_REF="refs/heads/main",
        ZUCAI_OPERATION="probe",
        API_FOOTBALL_KEY="offline-odds-placeholder",
        GITHUB_STEP_SUMMARY=str(summary),
    ).items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("ZUCAI_APIF_DAILY_CAP", raising=False)
    monkeypatch.setattr("zucai.sources.base.RateLimiter.wait", lambda self: None)
    db = tmp_path / "seed/zucai.db"
    db.parent.mkdir()
    engine = get_engine(db)
    init_db(engine)
    engine.dispose()
    now = datetime.now(UTC)
    quota = json.loads((ROOT / "data/fixtures/t22/quota_cases.json").read_bytes())["paid"]
    quota.update(date_utc=now.date().isoformat(), observed_utc=now.isoformat())
    path = db.parent / probe.QUOTA
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(quota))
    archive = tmp_path / "archive"
    export_feeds(db, archive, now.date(), "seed")
    asked = []

    def run(reply=offered, *args, http=200):
        """reply gives (rows, pages), or a whole body when the answer is meant to be refused."""

        def answer(request):
            url = urlsplit(request.url)
            endpoint, wanted = url.path.lstrip("/"), dict(parse_qsl(url.query))
            asked.append((endpoint, wanted))
            body = reply(endpoint, wanted)
            if isinstance(body, tuple):
                rows, pages = body
                paging = dict(current=int(wanted.get("page", 1)), total=pages)
                body = dict(get=endpoint, parameters=wanted, errors=[], results=len(rows))
                body.update(paging=paging, response=rows)
            left = {
                "X-RateLimit-Requests-Limit": "7500",
                "X-RateLimit-Requests-Remaining": str(7498 - len(asked)),
            }
            return body.pop("http", http), left, json.dumps(body, ensure_ascii=False)

        work = tmp_path / "work"
        work.mkdir()
        monkeypatch.chdir(work)
        command = (
            "cloud_feeds probe --run-id 77-1 --source apif --probe-kind odds --archive".split()
        )
        monkeypatch.setattr(sys, "argv", [*command, str(archive), *args])
        with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
            mock.add_callback("GET", re.compile(re.escape(probe.API) + "/.*"), callback=answer)
            main()
        assert not (work / "data/zucai.db").exists()
        return json.loads((work / "data" / probe.REPORT).read_bytes())

    return SimpleNamespace(
        run=run, asked=asked, archive=archive, summary=summary, root=tmp_path / "work/data"
    )


def stored(archive):
    return {
        path.relative_to(archive).as_posix(): path.read_bytes()
        for path in archive.rglob("*")
        if path.is_file()
    }


def test_fifteen_fixed_questions_answer_whether_whose_where_and_how_long(env):
    before = stored(env.archive)
    report = env.run()

    dates = [("odds", dict(date=day(n), bet="4")) for n in (1, -1, -3, -6, -8, -15)]
    more = [("odds", dict(date=day(1), bet="4", page=str(n))) for n in range(2, 7)]
    lists = [("odds/bets", {}), ("odds/bookmakers", {})]
    mapping = [("odds/mapping", {}), ("odds/mapping", dict(page="7"))]
    assert env.asked == [*lists, *dates, *mapping, *more]
    assert report["requests"] == len(env.asked) == probe.MAX_REQUESTS == 15

    assert report["handicaps"] == {"4": "Asian Handicap", "19": "Asian Handicap First Half"}
    assert report["bet"] == 4
    ahead = report["days"][day(1)]
    assert (ahead["pages"], ahead["read"], len(ahead["matches"])) == (9, 6, 6)
    assert [report["days"][day(n)]["pages"] for n in (-1, -3, -6, -8, -15)] == [1, 1, 1, 0, 0]
    assert ahead["matches"][0]["lines"] == {
        name: ["Home -0.5", "Away -0.5"] for name in ("甲公司", "乙公司")
    }

    text = env.summary.read_text()
    assert "问到 12 场，有让球盘的 9 场。" in text
    assert "甲公司 9、乙公司 6" in text and "England Premier League（39） 9" in text
    assert f"{day(-6)} 的比赛：共 1 页，读了 1 页、2 场。" in text
    assert f"{day(-8)} 的比赛：共 0 页，读了 1 页、0 场。" in text
    assert "登记的公司 3 家。" in text and "没问成 0 次。" in text

    # Every original stays with the run; the archive only learns how many requests were spent.
    originals = [p for p in (env.root / "raw").rglob("*.json") if not p.name.endswith("meta.json")]
    assert len(originals) == 15
    after = stored(env.archive)
    assert after.keys() == before.keys()
    changed = {name for name in after if after[name] != before[name]}
    assert changed == {probe.QUOTA, "feed_manifest.json"}
    for shown in (json.dumps(report), text, *map(bytes.decode, after.values())):
        assert "1.93" not in shown and "offline-odds-placeholder" not in shown
    assert not any("甲公司".encode() in raw or b"Handicap" in raw for raw in after.values())


def test_a_short_day_is_read_to_its_last_page(env):
    def reply(endpoint, asked):
        rows, pages = offered(endpoint, asked)
        return rows, 3 if pages == 9 else pages

    report = env.run(reply)
    assert len(env.asked) == 12 and env.asked[-1][1]["page"] == "3"
    assert report["days"][day(1)]["read"] == report["days"][day(1)]["pages"] == 3


def test_no_handicap_kind_asks_no_match(env):
    report = env.run(
        lambda endpoint, asked: (
            (named({1: "Match Winner", 9: "Handicap Result"}), 1)
            if endpoint == "odds/bets"
            else ([], 1)
        )
    )
    assert [endpoint for endpoint, _ in env.asked] == [
        "odds/bets",
        "odds/bookmakers",
        "odds/mapping",
    ]
    assert report["bet"] is None and report["days"] == {}
    assert "玩法表里没有亚洲让球盘。" in env.summary.read_text()


ONE_PAGE = dict(current=1, total=1)
NO_FIELDS = dict(league=None, fixture=None, update=None, bookmakers=None)
TEXT_PRICES = dict(quote(1, "2026-12-30"), bookmakers=[dict(name="甲公司", bets=[dict(id=4)])])
TEXT_PRICES["bookmakers"][0]["bets"][0]["values"] = ["Home -0.5"]


@pytest.mark.parametrize(
    "refusal",
    [
        dict(http=500, errors=[], paging=ONE_PAGE, response=[]),
        dict(errors={"date": "wrong"}, paging=ONE_PAGE, response=[]),
        dict(errors=[], response=[]),
        dict(errors=[], paging=ONE_PAGE, response=[NO_FIELDS]),
        dict(errors=[], paging=ONE_PAGE, response=[TEXT_PRICES]),
    ],
    ids=["http", "errors", "no-paging", "no-fields", "text-prices"],
)
def test_one_refused_day_keeps_its_original_and_the_rest_go_on(env, refusal):
    def reply(endpoint, asked):
        if asked.get("date") == day(-3):
            return dict(refusal, get="odds")
        return offered(endpoint, asked)

    report = env.run(reply)
    assert len(env.asked) == 15
    failed = [item for item in report["questions"] if item["outcome"] != "ok"]
    assert [item["parameters"]["date"] for item in failed] == [day(-3)]
    assert failed[0]["reason"] and failed[0]["raw_sha256"] and day(-3) not in report["days"]
    assert "没问成 1 次。" in env.summary.read_text()


def test_unknown_kinds_are_not_reported_as_no_handicap(env):
    refused = dict(get="odds/bets", errors={"plan": "not in this plan"}, response=[])
    report = env.run(
        lambda endpoint, asked: refused if endpoint == "odds/bets" else offered(endpoint, asked)
    )
    text = env.summary.read_text()
    assert report["bet"] is None and "玩法表没问成" in text and "没有亚洲让球盘。" not in text


def test_daily_reserve_stops_before_the_first_question(env):
    path = env.archive / probe.QUOTA
    quota = json.loads(path.read_bytes())
    quota.update(used=6500, remaining=1000)
    path.write_text(json.dumps(quota))
    manifest = json.loads((env.archive / "feed_manifest.json").read_bytes())
    manifest["files"][probe.QUOTA] = sha256(path.read_bytes()).hexdigest()
    (env.archive / "feed_manifest.json").write_text(json.dumps(manifest))
    report = env.run()
    assert env.asked == [] and report["requests"] == 0 and report["stopped"]
    assert [item["endpoint"] for item in report["questions"]] == ["odds/bets"]
    assert "玩法表没问成" in env.summary.read_text()


@pytest.mark.parametrize(
    "key,value",
    [
        ("GITHUB_ACTIONS", "false"),
        ("RUNNER_ENVIRONMENT", "self-hosted"),
        ("ZUCAI_OPERATION", "daily"),
        ("GITHUB_REF", "refs/heads/test"),
    ],
)
def test_only_a_manual_probe_on_main_may_ask(env, monkeypatch, key, value):
    before = stored(env.archive)
    monkeypatch.setenv(key, value)
    with pytest.raises(ValueError):
        env.run()
    assert env.asked == [] and stored(env.archive) == before


@pytest.mark.parametrize("extra", [("--leagues", "39"), ("--seasons", "2026")])
def test_scope_arguments_are_refused(env, capsys, extra):
    with pytest.raises(SystemExit):
        env.run(offered, *extra)
    assert env.asked == [] and "odds probe" in capsys.readouterr().err


def _steps():
    return WORKFLOW.read_text().split("  apis:\n", 1)[1].split("      - name:")


@pytest.mark.parametrize(
    "options,changes,valid",
    [
        ({}, {}, True),
        ({"max_requests": 15}, {}, False),
        ({}, {"LEAGUES": "39"}, False),
        ({}, {"SEASONS": "2026"}, False),
        ({}, {"ZUCAI_OPERATION": "daily"}, False),
        ({}, {"GITHUB_REF_NAME": "test"}, False),
    ],
)
def test_workflow_accepts_only_the_bare_kind(options, changes, valid):
    step = next(s for s in _steps() if "Validate dispatch options" in s)
    condition, script = step.split("        run: |\n", 1)
    assert "'odds'" in condition
    environment = dict(
        os.environ,
        DISPATCH_OPTIONS=json.dumps(dict(probe_kind="odds", **options)),
        ZUCAI_OPERATION="probe",
        GITHUB_REF_NAME="main",
        LEAGUES="",
        SEASONS="",
    )
    done = subprocess.run(
        ["bash", "-eu", "-c", textwrap.dedent(script)],
        env=environment | changes,
        capture_output=True,
    )
    assert (done.returncode == 0) is valid, done.stderr


def test_workflow_passes_only_the_kind(tmp_path):
    step = next(s for s in _steps() if "Probe API-Football permissions" in s)
    script = textwrap.dedent(step.split("        run: |\n", 1)[1])
    recorder = tmp_path / "python"
    recorder.write_text('#!/bin/bash\nprintf "%s\\n" "$@" > "$CAPTURE_ARGS"\n')
    recorder.chmod(0o755)
    subprocess.run(
        ["bash", "-eu", "-c", script],
        check=True,
        capture_output=True,
        env=dict(
            PATH=str(tmp_path) + os.pathsep + os.defpath,
            WORK_DIR=str(tmp_path / "work"),
            CAPTURE_ARGS=str(tmp_path / "args"),
            GITHUB_RUN_ID="77",
            GITHUB_RUN_ATTEMPT="1",
            PROBE_KIND="odds",
            PROBE_LEAGUES="",
            PROBE_SEASONS="",
        ),
    )
    assert (tmp_path / "args").read_text().split()[-4:] == [
        "--source",
        "apif",
        "--probe-kind",
        "odds",
    ]
```
