"""整季范围几个、每天问伤停哪几项（主干程序、存着的目录）。用法：scopes.py <数据分支检出目录> <库文件>"""
import collections, json, sqlite3, sys
from zucai.cloud_catalogue_backfill import catalogue_scopes
out = catalogue_scopes(sys.argv[1], "apif")
print(type(out), [ (k, len(v) if hasattr(v, "__len__") else v) for k, v in (out.items() if isinstance(out, dict) else enumerate(out))])
c = sqlite3.connect(f"file:{sys.argv[2]}?mode=ro&immutable=1", uri=True)
cols = [r[1] for r in c.execute("pragma table_info(apif_fixture_index)")]; print("索引表的列", cols)
print("接口比赛", c.execute("select count(*) from matches where source='apif'").fetchone())
