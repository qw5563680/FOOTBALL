"""空库装过国内 908 页以后，再补上国家队和对照表里的正式名字（真库里本来就有）。用法：seed42.py <库>，在仓库副本里跑"""
import json, sys
from sqlalchemy import select
from zucai.db import get_engine, session_scope
from zucai.models import Team
e = get_engine(sys.argv[1]); read = lambda p: json.load(open(p, encoding="utf-8"))
names = {x["canonical"] for v in read("data/team_aliases/api_football.json").values() for x in v.values() if isinstance(x, dict) and x.get("canonical")} | {x["canonical"] for x in read("data/api_football/nations_senior_approvals.json")["senior_approvals"]}
with session_scope(e) as s:
    have = set(s.scalars(select(Team.name))); new = sorted(names - have)
    for n in new: s.add(Team(name=n))
print("补上正式名字", len(new), "个")
