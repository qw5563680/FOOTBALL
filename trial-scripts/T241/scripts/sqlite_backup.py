"""T241 写单用：AUTOINCREMENT 的库用 backup 整库复制以后，记着的最大号跟不跟着走。只用标准库、内存库。"""
import sqlite3
a = sqlite3.connect(":memory:")
a.execute("CREATE TABLE teams (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT)")
a.executemany("INSERT INTO teams(id,name) VALUES(?,?)", [(i, f"t{i}") for i in range(1, 6)])
a.execute("UPDATE sqlite_sequence SET seq=10000 WHERE name='teams'")
a.execute("INSERT INTO teams(name) VALUES('x')")
a.execute("DELETE FROM teams WHERE name='x'")
a.commit()
b = sqlite3.connect(":memory:")
a.backup(b)
print("sqlite", sqlite3.sqlite_version, "复制出来的库记着的最大号", b.execute("SELECT seq FROM sqlite_sequence WHERE name='teams'").fetchone()[0], "表里最大", b.execute("SELECT max(id) FROM teams").fetchone()[0])
print("在复制出来的库里新建，领到", b.execute("INSERT INTO teams(name) VALUES('y')").lastrowid)
