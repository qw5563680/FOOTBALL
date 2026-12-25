# 几个赛事编号对应的名字（只读）。用法：names.py <程序根> 编号...
import sys
sys.path.insert(0, sys.argv[1] + "/src")
from zucai.league_registry import provider_entries
e = provider_entries("apif")
print({c: e[c]["config"].get("league") for c in sys.argv[2:] if c in e})
