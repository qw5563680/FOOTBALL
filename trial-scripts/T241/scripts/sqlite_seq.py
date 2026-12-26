"""T241 写单用：只用标准库 sqlite3 在内存库里试 SQLite 的发号规矩（不碰项目程序）。"""
import sqlite3
print("sqlite", sqlite3.sqlite_version)
def mk(auto):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE teams (id INTEGER NOT NULL PRIMARY KEY%s, name TEXT UNIQUE)" % (" AUTOINCREMENT" if auto else ""))
    return db
def new(db, name): return db.execute("INSERT INTO teams (name) VALUES (?)", (name,)).lastrowid
def seq(db):
    try: return db.execute("SELECT seq FROM sqlite_sequence WHERE name='teams'").fetchone()
    except sqlite3.OperationalError as e: return "没有 sqlite_sequence 表"
for auto in (False, True):
    print("== AUTOINCREMENT" if auto else "== 现在的写法（普通主键）")
    db = mk(auto)
    db.executemany("INSERT INTO teams (id,name) VALUES (?,?)", [(i, "t%d" % i) for i in (1, 2, 3, 4, 5)])
    print("  带编号插 1–5 以后 seq:", seq(db))
    db.execute("DELETE FROM teams WHERE id=5"); a = new(db, "a"); print("  删 5 再新建 → 编号", a, "seq", seq(db))
    db.execute("DELETE FROM teams WHERE id=?", (a,))
    rows = db.execute("SELECT id,name FROM teams ORDER BY id").fetchall(); floor = seq(db)
    # 模拟下一班：新库，只把还在的行带编号插回去
    db2 = mk(auto); db2.executemany("INSERT INTO teams (id,name) VALUES (?,?)", rows)
    print("  下一班还原（只有 1–4）以后 seq:", seq(db2), "→ 不补最大号就新建 → 编号", new(db2, "b"))
    if auto:
        db3 = mk(auto); db3.executemany("INSERT INTO teams (id,name) VALUES (?,?)", rows)
        db3.execute("UPDATE sqlite_sequence SET seq=? WHERE name='teams' AND seq<?", (floor[0], floor[0]))
        print("  下一班还原后把 seq 补到", floor[0], "→ 新建 → 编号", new(db3, "c"))
        db4 = mk(auto); print("  空表时 seq:", seq(db4)); db4.execute("INSERT INTO sqlite_sequence (name,seq) VALUES ('teams',?)", (floor[0],)); print("  空表先写 seq=", floor[0], "→ 新建 → 编号", new(db4, "d"))
        print("  库里的表:", [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")])
