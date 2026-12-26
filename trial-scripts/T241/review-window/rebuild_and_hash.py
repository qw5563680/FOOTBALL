"""把审查窗口消息里的 80 行试做补丁照原样拼出来，试几种空行写法对它报的 SHA-256。只写文件、算指纹，不执行、不套用。"""
import hashlib, sys, itertools
T = "deca69040e2387001f2aef60868aedd3ed091a0b63420a36a794c68d591ed260"
L = r'''--- a/src/zucai/models.py
+++ b/src/zucai/models.py
@@ -37,6 +37,8 @@
~
 class Team(Base):
     __tablename__ = "teams"
+    # A retired number must never be handed to a later team.
+    __table_args__ = {"sqlite_autoincrement": True}
~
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
~
~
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
     assert main(["db", "init"]) == 0'''.split("\n")
print("行数", len(L))
hit = None
for blank, tail in itertools.product((" ", ""), ("\n", "")):
    text = "\n".join(blank if l == "~" else l for l in L) + tail
    h = hashlib.sha256(text.encode()).hexdigest()
    print(repr(blank), repr(tail), h[:16], h == T)
    if h == T: hit = text
out = sys.argv[1]
text = hit if hit is not None else "\n".join(" " if l == "~" else l for l in L) + "\n"
open(out, "w", encoding="utf-8").write(text)
print("对上了" if hit is not None else "没对上，按「空行写一个空格、末尾换行」存", hashlib.sha256(text.encode()).hexdigest())
