"""今天要刷新的赛季、小结里等重新探测目录的名单各几项（主干程序、存着的目录）。用法：preview.py <数据分支检出目录> <时刻 ISO>"""
import sys
from datetime import datetime
from zucai import season_refresh
out = season_refresh.preview(sys.argv[1], datetime.fromisoformat(sys.argv[2]))
for k, v in out.items(): print(k, len(v) if hasattr(v, "__len__") and not isinstance(v, str) else v)
