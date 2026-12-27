"""比两份库的接口索引：原有的行变没变、多了哪些联赛。用法：python3 -I idxdiff.py <改前.db> <改后.db>"""
import sqlite3, sys
from collections import Counter
def rows(p):
    c = sqlite3.connect(f"file:{p}?mode=ro", uri=True); names = [r[1] for r in c.execute("pragma table_info(apif_fixture_index)")]
    return {r[0]: r for r in c.execute("select * from apif_fixture_index")}, names
a, n = rows(sys.argv[1]); b, _ = rows(sys.argv[2]); lg = n.index("league")
print("改前", len(a), "改后", len(b), "少了", len(set(a) - set(b)), "多了", Counter(b[k][lg] for k in set(b) - set(a)))
ch = [k for k in a if k in b and a[k] != b[k]]; print("原有的行变了", len(ch), Counter((a[k][lg], tuple(n[i] for i in range(len(n)) if a[k][i] != b[k][i])) for k in ch))
