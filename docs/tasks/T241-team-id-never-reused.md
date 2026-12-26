# T241 退掉的球队编号，以后不再发给别的队（治根）

## 来源

- 12-26 13:42 的故障（急修单 T240，小毛病清单 C80）：球队表的编号是「现有最大号加一」。并队时删掉的队要是正好占着最大号，下一支新队就领到同一个号，按编号记的旧账就记到了新队头上。T240 只把撞上的那一条换号记录去掉；「编号会重发」这件事本身，由本单堵上。
- 所有者 12-10：「遇到问题要一次性修复好，不要碰到一个问题修一个问题，到后面只会累计越来越多的问题」。
- 要赶在队名大单（T237）并队之前：T237-1 照批准清单建正式球队、T237-1 杯赛那一步和 T237-3 的并队，会一口气建很多队、删很多队。

## 大白话

- 球队编号好比门牌号。现在的规矩：新来的队领「最大的门牌号加一」。占着最大号的那一户搬走（被并掉）以后，下一户新来的就领到同一个门牌，登记本上按门牌记的旧账就算到了新住户头上。
- 改成：门牌号用过就作废，永远不再发。办法是记一个「用到过的最大号」，跟着存档走，每一班还原以后接着它往下发。
- 已经在用的编号，一个都不改。改完以后新来的队从 10001 号起领（现在最大的是 7108，中间到 10000 的号空着不用），一看就知道是改完以后建的。

## 怎么交

- 实现：Codex。分支 `codex/T241-team-id-never-reused`，PR 标题 `【AI交接】T241: 退掉的球队编号不再发给别的队`。
- 审查：DeepSeek。本单不改工作流文件，DeepSeek 可以合并。
- 合并前核对：核对窗口，在 T240 合并以后的主干上核（没有 T240，技术数据那一步存不了）。
- 合并后：本单改到每天出预测那条路（还原、存档），要派一班整条链确认（`operation=daily`，核对窗口派，Claude 核）。
- 先后：本单要在 T237-1「照批准清单建正式球队」那个小 PR、T237-1 杯赛那个 PR、T237-3 数据 PR **合并之前**合并。本单开工不用等别的单子；和 T240 互不相等（T240 是急修、先办，两张单不改同一个文件）。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会改到同一个文件**（对着主干 `653dea56e600ae3fa0eac7e7932404d08398eed1` 和开着的 PR 查的）：
   - 本单要改（照下面的参考改法）：`src/zucai/models.py`（`Team`，第 38–43 行）、`src/zucai/cloud_feeds.py`（第 107 行一带加两个常量，第 399 行 `export_feeds` 前面加两个小函数，第 437、563、768 行后面各加一行）、`tests/test_foundation.py`（第 25–46 行的表名单加一行）、`docs/ARCHITECTURE.md`（第 1494 行 `teams` 一节）、新测试。
   - `cloud_feeds.py`：T210-4、T218-1、T225-1、T237-2、#388（T170）也改它，改的是别的段（存档白名单第 139–147、825 行，子命令入口等）。`models.py`：T218-1 改 `MatchRound`。`tests/test_foundation.py` 的表名单：哪张单加新表也会改它。同一个文件不同段，后交审的先把主干并进来。
   - 开着的 PR：#537、#498 只和本单同碰 `docs/ARCHITECTURE.md`；#388 另碰 `cloud_feeds.py`。T240 改 `stats_rows.py`，本单不碰它。
2. **数法**：下面的数是 Claude 从数据分支 `4611592e3b1891f2073bd83214825a3a725200f9` 的文件直接数的，审查窗口用它自己的脚本重数过，一样。「行号」都指球队表的编号（`teams.id`）。几张并队审计表里叫 `team_id` 的那一列是数据来源自己的队号（接口队号、football-data 的队名），不是行号，没算进去；行号在 `provisional_team_row_id` 那一列。
3. **实现者拿不拿得到数据**：数据分支是公开的，拿得到；测试用自己造的小库。

**体检**：本单不改任何一行比赛、球队、技术数据，改后体检的数应当全部不变（库的指纹会变，因为库里多一张小表）。「改前的数」用核对窗口在主干上出的那一份（#534 评论 8072249696）；核对窗口 12-26 在数据 `4611592e` 上另有一份存底。

## 现状

1. `models.py` 第 41 行：球队表的编号是普通主键，没有别的设定。SQLite 对这种主键发的号是「表里现有的最大号加一」。Claude 用标准库在内存库里试过（不碰项目程序）：带编号插进 1 到 5，删掉 5，再新建一行，领到的是 5。
2. 每一班开头的还原（`cloud_feeds.py` 的 `restore_feeds`，第 724 行起）：先建空库（第 742 行），再把存档里的 `state/teams.jsonl` 连编号一起插回去（第 747–765 行）。存档里只有还在的球队；清单 `feed_manifest.json` 只记各表行数（第 563 行）。**没有任何地方记着「用到过的最大号」**，所以隔了一班照样会重发。
3. 新建球队一共六处，都不带编号、让 SQLite 发：`identity_canonical.py` 第 971 行、`identity_provider_only.py` 第 279 行、`sources/apif_ingest.py` 第 247 行、`sources/fd_ingest.py` 第 138 行、`sources/fdorg_ingest.py` 第 167 行、`sources/teams.py` 第 75 行。带编号插球队的只有还原那一处。
4. 删球队两处：`identity_canonical.py` 第 1020 行；`sources/apif_move.py` 第 60 行（`delete_if_unused`，调它的是 `stats_identity.py` 第 403 行、`sources/apif_reconcile.py` 第 737、787 行、`sources/apif_scoped_reconcile.py` 第 517 行）。
5. 按球队行号记账、后面的班还会读回来的地方（帮手只读清了一遍，审查窗口对过、补了一处；标「Claude 看过」的是 Claude 自己又读了那几行）。行号被别的队领走以后会怎样：

   | 记在哪 | 后面谁读 | 行号被别的队领走以后 |
   | --- | --- | --- |
   | 技术数据清单的 `identity_redirects` | `stats_rows.py` 第 240–279 行（Claude 看过） | 整个存档停下（12-26 的故障；T240 管） |
   | `state/audit/apif_scoped_identity_merges.csv` | `stats_scoped_identity.py` 第 344–358 行（Claude 看过） | 领走的是另一支占位队：还原时就抛「技术行与待并队的供应商编号或赛事不符」。领走的是有名字的队：不换号（第 350 行），那几行技术数据留在旧号上，后面 `stats_archive.py` 第 212 行比出对不上、第 224 行抛「身份或主客校验失败」（Claude 看过这几行） |
   | `state/audit/jc_canonical_identities.csv`（竞彩并队回执） | `identity_canonical.py` 第 660–671、709–714 行（Claude 看过） | 被并掉的旧行号只要又在库里，就抛「Same-club receipt contradicts the current team inventory」 |
   | 同一张回执，另一个读的地方 | `stats_people_identity.py` 第 257–262 行（审查窗口找到的，Claude 看过） | 被并掉的旧行号又在库里：这张回执**悄悄不算**，不报错。审查窗口说：那支队的教练、转会、名单可能认不到它头上 |
   | `state/audit/apif_provider_only_identities.csv` | `identity_provider_only.py` 第 271–274 行（Claude 看过） | 只查这个行号在不在库里；被别的队领走也**悄悄通过** |
   | `state/alias_candidates/jc.json` 的 `team_id` | `sources/sporttery_aliases.py` 第 171 行一带（帮手读的）；`jc_candidate_queue.py` 也读（审查窗口看的） | 前一处只比行号；后一处连名字一起比，认不错 |
   | 人员数据包里的 `team_id` | `stats_identity.py` 第 345–352、388–390 行（帮手读的） | 按光行号数「还有没有引用」：新队会顶着旧队的引用，它以后的 football-data 并队会被拒 |
   | `apif`／`fdorg`／`fd_identity_merges.csv` 等别的审计表 | 帮手读的 | 连名字或来源队号一起核，认不错 |

6. 数（数据 `4611592e`，Claude 数的，审查窗口重数过；脚本见最后一节）：
   - 球队 6,701 支，最大行号 7108。
   - 各处记着的行号，最大的：`identity_redirects` 旧 7093、新 7075；`scoped_identity_redirects` 旧 6154、新 7091；`apif_identity_merges.csv` 7092；`apif_scoped_identity_merges.csv` 6566；`fd_identity_merges.csv` 7093；`fdorg_identity_merges.csv` 1135；`jc_canonical_identities.csv` 7070；`jc_identity_merges.csv` 7090；`apif_provider_only_identities.csv` 7074；`alias_candidates/jc.json` 7091；竞彩并队回执里被并掉的行号 11 个，最大 450。**没有一处大过 7108。**
   - 已经被别的队领走的旧行号：只有 7093 这一个（`fd_identity_merges.csv` 里也是 Austin 那一条）。别的「旧行号还在库里」的，现在的名字都和记录对得上：`apif_identity_merges.csv` 7,973 行、`apif_scoped_identity_merges.csv` 351 行、`fd_identity_merges.csv` 47 行、`fdorg_identity_merges.csv` 9 行。
7. SQLite 自带的办法 `AUTOINCREMENT`（Claude 在内存库里试过，SQLite 3.53.1 和项目环境的 3.45.1 两版，不碰项目程序）：
   - 同一个库里，用过的号不再发（带编号插 1 到 5，删 5，新建，领到 6）。
   - 可下一班还原出来的是新库，它只认插回去的最大号：只插回 1 到 4，再新建，领到的还是 5。要把记下来的最大号补进库里的 `sqlite_sequence` 表，新建才从它后面接着发（补成 6，新建领到 7）；空表也可以先写进去。
   - 用 `backup` 整库复制，记着的最大号跟着走（补成 10000、建一支再删掉、复制，在复制出来的库里新建领到 10002）。程序里这样复制库的有四处：`stats_rows.py` 第 475 行、`stats_people_rows.py` 第 273 行、`identity_rehearsal.py` 第 114 行、`identity_trial.py` 第 129 行。
   - 库里会多出一张 `sqlite_sequence` 表。程序里把全部表名列出来的有七处：`fd_stats_links.py` 第 336 行、`source_results_audit.py` 第 93 行、`stats_archive.py` 第 94、259、433 行、`stats_period_queue.py` 第 17 行、`stats_period_relabel.py` 第 434 行。审查窗口逐处看过：都只问「某几张表在不在」，不会报错；用 `inspect().get_table_names()` 的地方看不到这张表（它试过）。Claude 没逐处读。
8. 测试：写单时没有哪条现有测试钉着「新队领到下一个号」（帮手搜的）。**12-27 补正**：#540（T240）12-26 合并以后有了一条靠旧办法的——`tests/test_t240_retired_team_id_redirect.py` 第 63–69 行的帮手 `_add_new_team` 靠 SQLite 把退掉的 5 号再发一遍来造场景（第 69 行 `assert team.id == 5`），本单一装它就不成立。Claude 给「做 T241」那句话之前没有对着当天的主干重查这一句；Codex 做到这里停下来在 #550 说明，Claude 的答复是 #550 评论 8100903401（帮手改成显式写旧 5 号，只改两行），所有者 12-27 03:11 说已经转给 Codex 的那句话里写着同意照评论里的办法改。把库里全部表名写死的有一处：`tests/test_foundation.py` 第 25–46 行，多出 `sqlite_sequence` 就不过（审查窗口跑出来的，Claude 看过这一段）。球队表的样子另外钉在：30 个测试文件里 44 行按位置写的 `INSERT INTO teams VALUES(...)`（Claude 数的）；`cloud_feeds.py` 第 752–753、767–768 行的字段清单和行数核对。
9. 存档一共四条路，都调 `export_feeds`（`cloud_feeds.py` 第 399 行）：
   - 主路：`cloud_feeds.py` 第 1814 行，直接往存档目录里存。
   - 比分刷新（`season_refresh.py` 第 558 行）、认队重试（`identity_retry.py` 第 400 行）、补采（`stats_batch.py` 第 1421 行）：先往一个空文件夹里存，再把清单整份换进存档（`stats_batch.py` 第 169–179 行，第 177 行换清单）。**那个空文件夹里没有上一版清单。** 这三条路的工作副本是把整个 data 目录复制过去的（`season_refresh.py` 第 490 行、`identity_retry.py` 第 279 行、`stats_batch.py` 第 387 行），库跟着走。
   - 审查窗口说：12-26 那 16 支新队就是比分刷新这条路建的。Claude 看到的：第 196 次补采的日志 05:43:36 有「比分刷新检查点已发布」，数据分支多出这 16 支的那一版（`4611592e`）是 05:43:33 存的。
10. 写 `feed_manifest.json` 的地方（审查窗口逐处看的；行号 Claude 对过）：从头新写一份的只有 `cloud_feeds.py` 第 595 行；别的都是读出来、改几项、整份写回，不认识的键会留着——`cloud_feeds.py` 第 711、1478 行，`stats_batch.py` 第 295 行，`cloud_candidate_review.py` 第 147 行，`cloud_fixture_batch_probe.py` 第 601 行，`cloud_people_probe.py` 第 588 行，`cloud_season_pages_probe.py` 第 297 行（两种探测都走它），`publication_history.py` 第 126 行往下（日报、记分板用），`archive_originals.py` 第 489、564 行（只改几处字节），`identity_gate_evidence_gen.py` 第 97、197、266、491 行（临时文件夹）。核清单的 `archive_info`（`cloud_feeds.py` 第 601–662 行）不查顶层有哪些键（Claude 看过）；审查窗口说整套测试里没有一条因为多了一个顶层键不过。
11. 从存档建库的入口全走 `restore_feeds`（Claude 搜到 17 处调用）。审查窗口看过：之后还会新建球队的是 `cloud_feeds.py` 第 1314 行那条主路（sync、apis、补历史、并队、批准建队）、`cloud_stats.py` 第 187 行（比分刷新、认队重试）、`identity_gate_evidence_gen.py`（临时重放）；`identity_gate_evidence.py` 第 177 行自己建一个内存库，球队全是带着编号插的，只读。

## 审查窗口试过的（参考改法）

审查窗口 12-26 在它自己的副本里，照「`AUTOINCREMENT`＋还原时补最大号＋旧存档从 10000 起」试做了一遍。是它试的，Claude 没跑、没套用；Claude 照它发来的原文拼出补丁、对过指纹（80 行，SHA-256 `deca69040e2387001f2aef60868aedd3ed091a0b63420a36a794c68d591ed260`），上下文行和主干 `653dea56` 对得上。它报的结果：

- 和存档、还原、补采、刷新、重试有关的 194 个测试文件，3,438 条全过。
- 它自己写的 6 条全过：同一班删了再建；隔班；旧存档没有键；整目录复制以后往空文件夹里存；`sources/teams.py` 那种直接写库的建法；建到一半回滚。
- 「没有起点数」的头一版跑过整套：9,192 条，1 条跳过，2 条不过——`tests/test_foundation.py` 的表名单，和 `tests/test_t68_canonical_approval.py` 空批准清单那一条（头一版往空库里写了 0，这是个坑）。改好以后只重跑了这两个文件；10000 那一版没跑整套。
- `ruff check`、`ruff format --check` 都过。
- 没试：整库的还原和存档；SQLite 3.45.1。

参考改法里没有的，Codex 要补：「范围」第 7 条的新测试、第 6 条的文档。Codex 可以直接用它，也可以换办法，验收一样。

```diff
--- a/src/zucai/models.py
+++ b/src/zucai/models.py
@@ -37,6 +37,8 @@
 
 class Team(Base):
     __tablename__ = "teams"
+    # A retired number must never be handed to a later team.
+    __table_args__ = {"sqlite_autoincrement": True}
 
     id: Mapped[int] = mapped_column(primary_key=True)
     name: Mapped[str] = mapped_column(String(collation="NOCASE"), unique=True)
--- a/src/zucai/cloud_feeds.py
+++ b/src/zucai/cloud_feeds.py
@@ -105,6 +105,8 @@
     "closing_odds": ("match_id", "bookmaker", "pool", "h", "d", "a", "basis"),
 }
 MANIFEST = "feed_manifest.json"
+TEAM_ID_HIGH = "team_id_high"
+TEAM_ID_FLOOR = 10_000  # Where an archive without the key starts: far above any number used so far.
 BACKFILL_COLLECTIONS = {source: f"{source}_backfill" for source in ("apif", "fdorg", "fd")}
 MANUAL_COLLECTIONS = {"apif_scoped", "canonical_apply", "identity_evidence"}
 # T68 第八节第 10 项的体积限制：单个赛事单次运行进数据分支的内容不超过 1 MB。
@@ -396,6 +398,23 @@
     }
 
 
+def _team_id_high(db) -> int:
+    """The largest team number ever handed out, including teams deleted since."""
+    high = db.execute("SELECT max(id) FROM teams").fetchone()[0] or 0
+    if db.execute("SELECT 1 FROM sqlite_master WHERE name='sqlite_sequence'").fetchone():
+        row = db.execute("SELECT seq FROM sqlite_sequence WHERE name='teams'").fetchone()
+        high = max(high, row[0] if row else 0)
+    return high
+
+
+def _restore_team_id_high(db, meta) -> None:
+    high = max(meta.get(TEAM_ID_HIGH, TEAM_ID_FLOOR), _team_id_high(db))
+    if not high:
+        return
+    if not db.execute("UPDATE sqlite_sequence SET seq=? WHERE name='teams'", (high,)).rowcount:
+        db.execute("INSERT INTO sqlite_sequence(name,seq) VALUES('teams',?)", (high,))
+
+
 def export_feeds(
     source: Path,
     archive: Path,
@@ -435,6 +454,7 @@
     with sqlite3.connect(source) as db:
         db.execute("BEGIN")
         check_db(db)
+        team_high = _team_id_high(db)
         for table, cols in TABLES.items():
             totals[table] = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
             query = f"SELECT {','.join(cols)} FROM {table}"
@@ -561,6 +581,7 @@
         "operation": os.environ.get("ZUCAI_OPERATION") or None,
         "created_utc": datetime.now(UTC).isoformat(),
         "counts": totals,
+        TEAM_ID_HIGH: team_high,
         "technical_data": technical_data,
         "sources": sources,
         "collection": collection or {},
@@ -766,6 +787,7 @@
                 count = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                 if count != meta["counts"][table]:
                     raise ValueError(f"{table} 行数校验失败")
+            _restore_team_id_high(db, meta)
             restore_sfc_state(db, archive, meta["files"])
             restore_rounds(db, archive, meta)
             restore_rounds(db, archive, meta, SHOOTOUTS)
--- a/tests/test_foundation.py
+++ b/tests/test_foundation.py
@@ -43,6 +43,7 @@
             "sfc_issues",
             "sfc_issue_matches",
             "predictions",
+            "sqlite_sequence",
         }
         conn.execute("INSERT INTO teams (name, aliases) VALUES (?, ?)", ("测试队", "[]"))
     assert main(["db", "init"]) == 0
```

## 范围

1. **规矩**：一个行号发给过一支球队，以后永远不发给别的球队。同一班里建了又删的算，隔了班的也算。
2. **记一个「用到过的最大行号」，跟着存档走，以库里记着的为准**：
   - 还原时（`restore_feeds`，球队插回去以后）：把存档清单里的最大号补进库里，和球队表现有最大行号取大的。之后这个库里新建的球队，行号都大过它。
   - 存档时（`export_feeds`）：从库里读出「发过的最大行号」（库里记着的和球队表现有最大行号取大的，建了又删的也算），写进 `feed_manifest.json` 一个新的顶层键（参考改法叫 `team_id_high`，名字 Codex 可以换）。
   - **不去存档目录里找上一版清单**：「现状」第 9 条那三条旁路是往空文件夹里存的，那里没有上一版清单。
   - 清单从头新写的只有 `export_feeds` 一处，别的地方整份写回、不认识的键会留着（「现状」第 10 条）。Codex 交审时自己复核一遍：哪一条路存出来的清单都不能把这个键丢了、也不能让它变小。
3. **旧存档的清单里没有这个键时**（合并后的头一班）：从 10000 起——最大号取 10000 和球队表最大行号里大的那个，头一支新队领 10001。
   - 为什么不去各处记录里找最大值：现在各处记着的行号最大 7108（「现状」第 6 条），10000 比哪一处都大；去各处找最大值的那一段程序只用得上一次，却要放在每天还原的路上，哪个文件的列变了，还原就停，预测跟着停。10000 以后的号，一看就知道是改完以后建的队。（审查窗口的建议，Claude 采纳。）
   - 合并前，核对窗口照「现状」第 6 条的数法再数一遍：各处记着的行号都小于 10000。
4. **六处新建都要走到这条规矩，不许有哪一处绕得过去。** 用库自己的机制最稳（`AUTOINCREMENT`，直接写库的建法也管得到）；Codex 用别的办法也行，验收一样。
5. **从存档建库的入口都要带上最大号。** 现在全走 `restore_feeds`（「现状」第 11 条），补在这一处就都带上；Codex 在 PR 里确认没有绕过它建库、之后还新建球队的路。
6. **文档**：`docs/ARCHITECTURE.md`「数据模型」`teams` 一节写明行号不重发、清单里新加的键和它的取值规矩（旧存档从 10000 起）。
7. **测试**（自己造的小库）：
   - 同一班：建几支队，删掉最大行号那支，再新建——新行号大过被删的那个。
   - 跨班：存档 → 新库还原 → 再新建——新行号大过上一班发过的最大行号（包括上一班建了又删的）。
   - 旧存档（清单没有新键）还原：头一支新队领 10001；球队表最大行号已经大过 10000 的，领「球队表最大行号加一」。
   - 旁路：还原 → 把整个目录复制一份 → 在副本里建一支再删掉 → 往空文件夹里存——清单里的值算上了建了又删的那一支，不变小。
   - 六处新建各有一条（可以写成一个带参数的测试）。
   - 同一份数据连存两遍：除了清单里记时间的 `created_utc`，两份存档逐字节一样。存了再还原再存，值不变小。
   - 现有测试：用 `AUTOINCREMENT` 的话，只许在 `tests/test_foundation.py` 的表名单（第 25–46 行）里加 `sqlite_sequence` 一行，别的一条不改；真有哪条非改不可，停下来在 PR 里说明。（12-27 补正：多一处例外，`tests/test_t240_retired_team_id_redirect.py` 的帮手 `_add_new_team` 改两行，见现状第 8 条的补正。）

## 不做

- 不改已有球队的行号；不给 7093 那支新队换号。
- 不动 T240 的做法（留着当保险）。不放宽「现状」第 5 条表里各处的核对：行号不重发以后，它们报错就是对的。
- 不去读各处审计表、换号表来推初值（见「范围」第 3 条）。
- 不改 `state/teams.jsonl` 的样子（还是一行一支队：编号、名字、别名）。不新加 `state/` 下面的文件；真要新加，得登记 `cloud_feeds.py` 第 139–147、825 行两处白名单，停下来在 PR 里说明。
- 不手改数据分支。不改工作流文件。
- 证据文件里 `state/teams.jsonl#/line/N` 这种「第几行」的指针不在本单（只有写的地方、没有程序去读；删一支队，后面的行数都会变）。记进小毛病清单，另办。
- 开发电脑上早先建好的旧库不管（云端每一班都是新建库）。

## 验收标准

1. **交审时（Codex）**：新测试和相关测试文件的运行结果贴在 PR 上；整套测试看 CI；`ruff check src tests`、`ruff format --check src tests` 不报错。PR 里另外写清四样：选了哪种办法；六处新建怎么保证都走到；从存档建库的入口、写清单的地方复核的结论；能不能只退代码（旧程序读带新键的存档行不行）。
2. **合并前核对（核对窗口，断网，整库，T240 合并以后的主干；下面的数是数据 `4611592e` 上的预期，数据换了照那一份重数）**：
   - 先数：各处记着的行号最大值小于 10000（现在最大 7108）。不小于，就停下来告诉 Claude，起点要换。
   - 还原：库里记着的最大号是 10000；球队 6,701 支、最大行号 7108，不变。
   - 不联网存一遍：`feed_manifest.json` 多一个键、值 10000；`state/teams.jsonl` 和别的存档文件逐字节不变（清单自己因为多了这个键、换了 `created_utc` 会变）；技术数据清单不变。
   - 在副本里试：新建一支队（领 10001）、删掉、再新建一支（领 10002）；存档（值 10002）→ 新库还原 → 再新建（领 10003）。
   - 体检：除了库的指纹，改前改后的数全部相同。每天那条路出的预测：除了库的指纹（`database_sha256` 这一类字段）和时间，逐字节相同（正式模型 `t148-v1`）。
   - 试合并没有冲突，全套测试、`ruff` 通过。
3. **合并后（核对窗口派一班 `operation=daily`；Claude 核）**：
   - 这一班六步成功；正式模型还是 `t148-v1`，每一批都出预测。
   - 数据分支 `feed_manifest.json` 有新键，值不小于 10000，也不小于 `state/teams.jsonl` 里的最大行号。
   - `state/teams.jsonl` 和上一版比：这一班新建的队，行号都大过 10000；旧行要是变了，逐行说得出是哪一步改的（认队、补别名、并队）。
   - 后面跟的那一班补采（比分刷新、技术数据两个检查点走的都是旁路）：还原成功、存档成功，清单里还带着这个键，值没变小。
   - 齐了 Claude 在 PR 上发回执；哪一条不齐，不发，直接告诉所有者卡在哪。

## 以后要补（埋点，记进任务表）

- T237 并队前、后各看一眼最大号：并队会删很多行，之后新建的队行号都应当更大。写进 T237-5 整库验收。
- `state/teams.jsonl#/line/N` 指针会随删队变位（小毛病清单另记一条）。
- 「现状」第 5 条表里「悄悄通过」「悄悄不算」「只比行号」的三处（`identity_provider_only.py`、`stats_people_identity.py`、`sources/sporttery_aliases.py`）没有加名字核对：行号不重发以后不会认错，就不加了；以后要是再出现行号换主人的路子，这三处要补。
- 这次改动要是合并以后又退回、以后再装回来：起点 10000 要换成比当时各处记着的行号都大的数（退回期间旧程序存的清单不带这个键，旧程序也可能又把退掉的号发出去）。

## 和别的单子的关系

- T240：急修、先办，和本单互不相等。它去掉 7093 那条旧记录；本单保证以后不再出现第二个 7093。
- T237：本单在它的并队之前合并（见「怎么交」）。
- T238（补采存档）改 `stats_tail.py`、`stats_batch.py`：照参考改法，本单不碰这两个文件。
- `cloud_feeds.py` 的几张单见「写单时查过的三样」第 1 条。

## 附：写单时试做过的

- `id_stores.py`：数各处记着的行号最大多少、几个已不在球队表。`look_csv.py`：看并队审计表的列，查「旧行号还在库里」的名字对不对得上。`extra.py`：补数三样（fdorg 那 9 行的名字、竞彩并队回执里被并掉的行号、`jc_identity_merges.csv` 两列）。`sqlite_seq.py`、`sqlite_backup.py`：在内存库里试 SQLite 的发号规矩和整库复制。都只读，不碰项目程序。数据：数据分支 `4611592e` 的 `state/teams.jsonl`、`state/stats_rows_manifest.json`、`state/audit/` 下七张表、`state/alias_candidates/` 下三个文件。
- 帮手只读清查的结论（主干 `653dea56` 的导出）另交核对窗口。
- Claude 没试的：任何一种改法（参考改法是审查窗口试的）；整库还原、存档。
