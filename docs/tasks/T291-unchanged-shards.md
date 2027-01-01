# T291 技术数据存一遍：没变的包不再解开重比

## 来源

- 任务表 #228「为赶进度先放下的（埋点）」里 12-26 T238 那一行：T238 只把「多久存一遍」放宽了，「存一遍」本身的做法没改（每遍整份重写、整份核对），写明以后另出一张。就是这一张。
- 审查窗口 01-01 读程序、翻运行日志、断网试过，写了参考改法和 6 条测试（[#228 的评论 8276918531](https://github.com/qw5563680/FOOTBALL/issues/228#issuecomment-8276918531)）。下面的用时和包数是审查窗口量的，我没重量；我核过的写在「试过的」。
- 所有者 12-30 17:45 点过头：单子写好、审查窗口看过、DeepSeek 审过进了主干的，Codex 窗口自己拿去写；只是写。

**它帮我们比赔率多知道什么**：不多知道。它让技术数据每存一遍少花一分半到两分半（推的），每天的整条链和晚上的补采各省一点；T197-2 第 5 步大批补技术数据那几天省得多一些。

每天的预测一个数不变；不问接口，不花钱，不碰 `data/`，不改表，不改存档的样子。

## 大白话

1. **现在：每存一遍，先把上一版三百多个包全部解开，一行一行和库里比一遍**，确认老数据一行没少、一行没变，再打新包。可是一班下来真变了的只有几包（第 637 班 331 包里变了 5 包，第 636 班 9 包），其余三百多包每回都在白白解开再比。
2. **改成：先把这一版的包打好、算好指纹，再和上一版的单子对。** 名字、大小、SHA-256、行数都一样的那一包，就是一个字节没变，不再解开；别的包照旧一行一行核对。
3. 该拦的照样拦：老数据少一行、变一行、挪到别的赛季，照样停，一个包也不传。上一版每一包的大小和指纹照旧逐包核对（放坏了的包照样发现）。
4. 带「改正球队归属」名单的那一班，照旧全部解开核对。

## 怎么交

- 做的人：Codex，哪个窗口拿照任务表那一行。分支 `codex/T291-unchanged-shards`，一个 PR，标题 `【AI交接】T291: 技术数据存一遍，没变的包不再解开重比`。
- 审查：DeepSeek；合并前核对：核对窗口。不改工作流文件，不碰 `data/`，不改表，能整个退回。
- 要改的文件：`src/zucai/stats_rows.py`（只动 `publish_rows`），`docs/ARCHITECTURE.md` 两处（附一只改了头一处，第二处见范围第 6 条）；新测试 `tests/test_stats_unchanged_shards.py`。
- 合并以后跟一班整条链（`operation=daily`）确认，能和挨着合的共用。
- 这是一张填空档的小单，不急：手上有新模型的活先做新模型的。大考的试跑和真跑中间别合。

## 现状（主干 `ebc1b225f7fd646d1bf87ef6b2f7ba7db4640d29`）

1. `src/zucai/stats_rows.py` 第 570 行 `publish_rows`。第 625 到 643 行：只要有上一版，就用 `_download_shards` 把上一版的包全部取来，交给 `_apply(..., verify_only=True)` 一行一行和库里比；比完把上一版的包按（联赛，赛季）记进 `verified_shards`。
2. 这一版的包在前面读库那一遍就打好了（第 608 到 623 行）；第 644 行起是算指纹、起名、上传。第 653 到 661 行：新包的名字、大小、SHA-256、行数和上一版某一包全一样，就沿用上一版那一包、不再上传。
3. 也就是说：哪些包没变，第 2 步自己就知道；第 1 步却在知道以前把所有包都解开比了一遍。
4. 调用的地方：`src/zucai/stats_batch.py` 第 1502 行（每天的整条链、补采都走这里），`src/zucai/stats_benchmark.py` 第 68 行。`team_corrections` 只有 `src/zucai/cloud_stats.py` 第 273 行那一处会带。每天那一班和补采都会读那份改正名单，可是只有这一班真改了行，才把它带进 `publish_rows`（`src/zucai/stats_batch.py` 第 1440、1513 行）；平时的班不带，所以省得到。
5. 审查窗口量的（没重量）：第 636 班这一步 437 秒，第 637 班 304 秒，补采第 251 趟 394 秒；一天存两三遍（每日整条链一班一遍，补采有的趟存、有的趟不存）。

## 范围（参考改法见附一，可以直接用）

1. `publish_rows` 里把顺序换过来：先把这一版的包全打好、算好指纹，和上一版的单子对出哪几包一字节没变；再取上一版的包去核对，**一字节没变的那几包不交给 `_apply`**，别的照旧交。
2. `_download_shards` 照旧对上一版每一包核大小和 SHA-256，一包不少（没变的包也核）。
3. 带 `team_corrections` 的那一班，照旧全部交给 `_apply`。
4. 「这一包和上一版一样」只认四样全等：名字、大小、SHA-256、行数（就是现在第 653 到 661 行那一个判断，不许放宽成只看名字或只看行数）。
5. 写进这一版单子的每一包，照旧是自己的一份（不和上一版的单子共用同一个对象）。
6. `docs/ARCHITECTURE.md` 讲这件事的两处都照实改。头一处在第 1202 行前后，附一里有。第二处附一里没有，要自己改：第 2425、2426 行现在写「`publish_rows` 在同一只读事务里核对当前行、计算快照、分赛事赛季压缩，再逐个流式核对历史分片。」「所有历史行都通过后才上传，未变化的附件沿用原描述。」，改成「`publish_rows` 在同一只读事务里核对当前行、计算快照、分赛事赛季压缩。上一版的分片逐个核对大小和哈希，和新打的包字节相同的不再解开，其余的逐行流式核对。」「都通过后才上传，未变化的附件沿用原描述。」（这两句是审查窗口看单子时补的，#658 的评论 8277758227）。
7. 新测试至少有这几条（参考里是 6 条）：只变了一个赛季时，只解开那一个赛季的包；老数据少一行、变一行、挪到别的赛季，照样停、一个包也不传；带改正球队归属的那一班，每个赛季的包都解开。

## 不做

- 不动 `restore_rows`（还原那一头）：还原照旧核对完整快照。
- 不动 `_apply`、`_download_shards`、`_read_shard` 本身，不动包怎么分、怎么命名、怎么压。
- 不动「多久存一遍」（T238 定的 15 分钟或 600 次请求）。
- 不动 `stats_batch.py`、`cloud_stats.py`、工作流文件、`data/`，不改表，不改单子（manifest）的样子和版本号。
- 不借这一张去省「打新包」那一段（每遍还是整份重打）；那一段要不要省，看这一张装上以后量出来的数再说。

## 写单时查过的三样（`AGENTS.md`）

1. **会不会和别的单子改到同一个文件**：开着的 #642、#644、#647、#650、#654、#655 都不改 `src/zucai/stats_rows.py`（我对着各自的改动查的）；#642、#644、#647、#654、#655 也改 `docs/ARCHITECTURE.md`，撞不撞看下一句。T289、T290 两张单子里没有 `stats_rows`。审查窗口试过：这几张各自先合进去，参考改法都贴得上；和 T289、T290 的参考改法一起贴也不撞（没重试）。
2. **数法**：「包」指单子里 `row_shards` 的一项（现在一个联赛一个赛季正好一包：审查窗口数了六份存档的清单，都是 331 包、331 对，我没重数）。「用时」看日志里 `publish_rows 结束（成功），用时 … 秒` 那一行。
3. **实现者拿不拿得到同一份数据**：测试只用 `tests/test_stats_rows.py` 里现成的离线样本，拿得到。整库的用时实现者不用量，核对窗口量。

## 验收标准

### 甲、交审以前（Codex）

1. `python -X utf8 -m pytest tests/test_stats_unchanged_shards.py tests/test_stats_rows.py tests/test_stats_archive.py tests/test_t201_stats_archive.py tests/test_fd_stats_archive.py tests/test_t32_identity.py` 全过；`ruff check src tests`、`ruff format --check src tests` 过。
2. 新测试里「只解开变了的那一包」那一条，把改动退掉（换回主干的 `stats_rows.py`）必须失败；贴出来。
3. PR 里写明和参考改法不一样的地方、为什么。

### 乙、合并以前（核对窗口，断网，副本）

1. 同一份还原出来的库、同一份上一版的单子，主干和这个头各存一遍：出来的单子、每一包的名字、大小、SHA-256、行数、快照指纹一字不差。
2. 这个头那一遍：解开了几包、没解开几包，用时各多少，写明。
3. 故意弄坏三样各试一次，都要停、一个包也不传：库里删掉一行老数据；改掉一行老数据的一个值；把一行挪到别的赛季。再试一次把缓存里一个没变的包改坏一个字节，也要停（大小、指纹那一道）。
4. 每天的预测变没变，写明（应当没变：这一步只管存，不动库里的数）。

### 丙、合并以后（Claude 收）

1. 合并后头一班整条链成功；日志里 `publish_rows` 那一行的用时，比第 637 班的 304 秒少（行数差不多的时候）。少多少照实写；没少，照实写、查原因。
2. **再下一班还原成功**（还原那一头照旧核对完整快照，它过了才算这一版存对了）。
3. 头一趟真存了东西的补采也成功，用时写上。

## 以后要补（同时记进任务表 #228 的埋点）

- 「打新包」那一段每遍还是整份重打，没省。等这一张装上、量出一遍还剩多少秒再定要不要出单。
- 带改正球队归属的那一班没省（照旧全部解开）。这样的班很少，先不管。

## 试过的

- 审查窗口（断网；数是审查窗口的，我没重跑）：同样的库、同样的结果，一遍从 49 到 57 秒变成 35 秒（库里 84 万行、40 包）；照同样的比例，真的一遍省一分半到两分半（推的，整库没量）。新测试 6 条过；有关的测试 96 份 1614 条全过；故意改坏 11 处，9 处抓得住，没抓住的两处是「大小不比」「行数不比」，指纹一样的时候这两样必然一样。整套测试没跑。
- 我（01-01 17:10，断网，草稿副本）：附一的 SHA-256 对得上；在主干 `ebc1b225f7fd646d1bf87ef6b2f7ba7db4640d29` 上贴完的树是 `0e46677170b492e551f3c4e3e84fc56dfe44e8f1`（在 `e92ced54f80b2013f4afcd02119b36ae094a86ad` 上是 `fc43b6a155f6dc88adcaded8896608dace734c52`，和审查窗口写的一样）；`ruff check`、`ruff format --check` 过；新测试 6 条过；甲 1 里另外五份测试文件全过。
- 我没试的：整库存一遍的用时；乙里那几样弄坏的；整套测试。

## 附一 参考改法（审查窗口写的；3 个文件，加 146 减 24；215 行，SHA-256 `9535fb7e195cb38364c97542bf8cc3c877cfdc96fba310cd1854a88d0e93192f`，末尾留一个换行）

在主干 `ebc1b225f7fd646d1bf87ef6b2f7ba7db4640d29` 上 `git apply` 贴得上。

````diff
diff --git a/docs/ARCHITECTURE.md b/docs/ARCHITECTURE.md
index 8fe3e81..de65b72 100644
--- a/docs/ARCHITECTURE.md
+++ b/docs/ARCHITECTURE.md
@@ -1198,7 +1198,8 @@ manifest 记录 release tag、文件名、SHA256、大小和行数，数据分
 省略 `--release` 时恢复清单中所有月份及其序号库，并核对完整快照。
 逐行校验仅在行表装回后执行，旧 version 1 归档仍支持。
 同一批次 restore 与 publish 共用临时的按 SHA256 命名的压缩分片缓存，历史分片只下载一次；
-发布前仍校验缓存大小、哈希、行数及历史行内容，批次结束即删除缓存，不增加数据分支文件。
+发布前仍逐包校验缓存的大小和哈希。新打的包和上一版那一包字节相同，内容就没有变，不再解开；
+其余的照旧核对行数和历史行内容（改正球队归属的那一班照旧全部核对）。批次结束即删除缓存，不增加数据分支文件。
 
 版本切换不是自动兼容发布：T31 代码不接受 v2；T32 普通导出拒绝丢弃尚未发布分片的 v1 行表。
 真实验收时由审查者协调暂停普通作业（含已排队旧代码运行），完成首次 stats-backfill 迁移和 T32 合入，
diff --git a/src/zucai/stats_rows.py b/src/zucai/stats_rows.py
index c234353..ae8d683 100644
--- a/src/zucai/stats_rows.py
+++ b/src/zucai/stats_rows.py
@@ -622,26 +622,9 @@ def publish_rows(
 
             check_stats(db, visit=write_row)
         snapshot = snapshot_rows.result()
-        verified_shards = {}
-        if previous and previous.get("row_shards"):
-            with closing(
-                _download_shards(previous, Path(temporary), release, shard_cache=shard_cache)
-            ) as prepared:
-                _apply(
-                    db,
-                    prepared,
-                    database,
-                    scoped=scoped,
-                    verify_only=True,
-                    redirects=redirects,
-                    period_relabel=period_relabel,
-                    team_corrections=team_corrections,
-                    fd_seasons=fd_seasons,
-                )
-            for shard in previous["row_shards"]:
-                scope = (shard["league"], shard["provider_season"])
-                verified_shards.setdefault(scope, []).append(shard)
-        shards = []
+        earlier, built = {}, []
+        for shard in (previous or {}).get("row_shards", ()):
+            earlier.setdefault((shard["league"], shard["provider_season"]), []).append(shard)
         for (league, season), (compressed, _stream, counts) in sorted(groups.items()):
             slug = re.sub(r"[^a-zA-Z0-9-]", "", league) or "league"
             slug += "-" + hashlib.sha256(league.encode()).hexdigest()[:8]
@@ -653,19 +636,40 @@ def publish_rows(
             expected = dict(name=name, size=compressed.stat().st_size, sha256=digest, **metadata)
             asset = next(
                 (
-                    shard.copy()
-                    for shard in verified_shards.get((league, season), ())
+                    shard
+                    for shard in earlier.get((league, season), ())
                     if all(shard[field] == value for field, value in expected.items())
                 ),
                 None,
             )
+            built.append((asset, compressed, name, metadata))
+        if earlier:
+            # A new shard with the bytes of a published one has its rows, in its scope. Only the
+            # other published shards can have lost or changed a row, or still need a correction.
+            same = set() if team_corrections else {id(asset) for asset, *_ in built}
+            with closing(
+                _download_shards(previous, Path(temporary), release, shard_cache=shard_cache)
+            ) as prepared:
+                _apply(
+                    db,
+                    (pair for pair in prepared if id(pair[0]) not in same),
+                    database,
+                    scoped=scoped,
+                    verify_only=True,
+                    redirects=redirects,
+                    period_relabel=period_relabel,
+                    team_corrections=team_corrections,
+                    fd_seasons=fd_seasons,
+                )
+        shards = []
+        for asset, compressed, name, metadata in built:
             if asset is None:
                 target = out / name
                 os.replace(compressed, target)
                 asset = upload_verified(release, tag, target)
                 keep_uploaded(shard_cache, asset, target)
                 asset.update(metadata)
-            shards.append(asset)
+            shards.append(asset.copy())
         receipts = publish_receipts(database.parent, previous, release, tag)
         block = {
             "version": 3,
diff --git a/tests/test_stats_unchanged_shards.py b/tests/test_stats_unchanged_shards.py
new file mode 100644
index 0000000..49716c6
--- /dev/null
+++ b/tests/test_stats_unchanged_shards.py
@@ -0,0 +1,117 @@
+"""A checkpoint opens only the published shards that it does not repeat byte for byte."""
+
+import copy
+import json
+import sqlite3
+from contextlib import closing
+from types import SimpleNamespace
+
+import pytest
+
+from test_stats_rows import FIXTURE, LocalRelease, publish, seed
+from zucai import stats_rows
+from zucai.db import get_engine, session_scope
+from zucai.models import Match, MatchStat
+from zucai.stats_archive import read_rows_manifest, row_snapshot
+from zucai.stats_schema import STATS_COLUMNS
+
+SEASONS = ("2223", "2324", "2425")
+
+
+@pytest.fixture
+def library(tmp_path):
+    """Three seasons of one league, two rows in each."""
+    path = tmp_path / "feeds.db"
+    seed(path, versions=0)
+    data = json.loads(FIXTURE.read_text())
+    engine = get_engine(path)
+    with session_scope(engine) as session:
+        for season in SEASONS:
+            day = f"20{season[:2]}-11-05"
+            match = f"fd:E0:{day.replace('-', '')}:home:away"
+            kickoff = f"{day}T19:00:00Z"
+            session.add(Match(**dict(data["matches"][0], match_id=match, kickoff_utc=kickoff)))
+            session.flush()
+            for version in (1, 2):
+                stat = dict(copy.deepcopy(data["stat"]), match_id=match, provider_fixture_id=match)
+                stat.update(version=version, value=version, raw_sha256=f"{version}" * 64)
+                session.add(MatchStat(**stat))
+    engine.dispose()
+    return path
+
+
+@pytest.fixture
+def opened(monkeypatch):
+    """The seasons of the shards whose rows were read, not merely checked as files."""
+    seasons, read = [], stats_rows._read_shard
+
+    def counted(compressed, shard, diagnostics):
+        seasons.append(shard["provider_season"])
+        yield from read(compressed, shard, diagnostics)
+
+    monkeypatch.setattr(stats_rows, "_read_shard", counted)
+    return seasons
+
+
+def _change(path, statement):
+    with closing(sqlite3.connect(path)) as db, db:
+        db.execute(statement)
+
+
+def test_only_a_changed_season_is_read_again(tmp_path, library, opened):
+    release = LocalRelease(tmp_path / "release")
+    first = publish(library, tmp_path / "one", release)
+    assert [shard["provider_season"] for shard in first["row_shards"]] == list(SEASONS)
+    again = publish(library, tmp_path / "two", release, run_id="two")
+    assert opened == [] and again["row_shards"] == first["row_shards"]
+    assert again["snapshot"] == first["snapshot"]
+    assert not list((tmp_path / "two").glob("stats-rows-*"))
+
+    with closing(sqlite3.connect(library)) as db, db:
+        row = list(db.execute("SELECT * FROM match_stats WHERE id=3").fetchone())
+        for name, value in dict(id=7, version=3, raw_sha256="3" * 64).items():
+            row[list(STATS_COLUMNS["match_stats"]).index(name)] = value
+        db.execute(f"INSERT INTO match_stats VALUES ({','.join('?' * len(row))})", row)
+    grown = publish(library, tmp_path / "three", release, run_id="three")
+    assert opened == ["2324"]
+    old, new = first["row_shards"], grown["row_shards"]
+    assert new[0] == old[0] and new[2] == old[2]
+    assert new[1]["rows"] == 3 and new[1]["sha256"] != old[1]["sha256"]
+    with closing(sqlite3.connect(library)) as db:
+        assert grown["snapshot"] == row_snapshot(db)
+
+
+@pytest.mark.parametrize(
+    "damage,error",
+    [
+        # One digit for another: the packed season keeps its size.
+        ("UPDATE match_stats SET value=8 WHERE id=3", "冲突"),
+        ("DELETE FROM match_stats WHERE id=3", "不完整"),
+        ("DELETE FROM match_stats WHERE id IN (3,4)", "不完整"),
+        (
+            f"UPDATE match_stats SET version=3, raw_sha256='{'3' * 64}',"
+            " (match_id, provider_fixture_id) ="
+            " (SELECT match_id, provider_fixture_id FROM match_stats WHERE id=1) WHERE id=3",
+            "冲突",
+        ),
+    ],
+    ids=["changed", "lost", "season lost", "moved to another season"],
+)
+def test_a_lost_or_changed_row_still_stops_the_checkpoint(tmp_path, library, opened, damage, error):
+    release = LocalRelease(tmp_path / "release")
+    before = publish(library, tmp_path / "one", release)
+    stored = sorted(path.name for path in (release.root / "stats-raw-202611").iterdir())
+    _change(library, damage)
+    with pytest.raises(ValueError, match=error):
+        publish(library, tmp_path / "two", release, run_id="two")
+    assert "2324" in opened and "2425" not in opened
+    assert read_rows_manifest(library) == before
+    assert sorted(path.name for path in (release.root / "stats-raw-202611").iterdir()) == stored
+
+
+def test_a_run_that_corrects_teams_reads_every_season(tmp_path, library, opened):
+    release = LocalRelease(tmp_path / "release")
+    first = publish(library, tmp_path / "one", release)
+    nothing = SimpleNamespace(corrected=lambda table, row: None)
+    again = publish(library, tmp_path / "two", release, run_id="two", team_corrections=nothing)
+    assert opened == list(SEASONS) and again["row_shards"] == first["row_shards"]
````
