"""试装文件过程序自己的检查（断网）。用法：cd <装好的副本> && PYTHONPATH=<装好的副本>/src python -B chk_trial2.py"""
import json
from zucai import nations, stats_identity
from zucai.cloud_identity import validate_global_ids
from zucai.identity_categories import load_categories
from zucai.identity_first_teams import _approved
from zucai.league_registry import load_registry
from zucai.sources.apif_aliases import validate_approvals
from zucai.sources.apif_identity_guard import load_exclusions, load_geography

O = lambda p: json.load(open(p, encoding="utf-8"))
A = O("data/team_aliases/api_football.json")
validate_approvals(A, require_metadata=True)
validate_global_ids(A, {})
print("接口对照表过，共", sum(len(v) for v in A.values() if isinstance(v, dict)), "条")
print("改名收下", len(stats_identity.approved_fd_merges()), "；排除单", len(load_exclusions()))
cats = load_categories(load_registry())
print("类别", len(cats), "，其中批准的", sum(x["status"] == "approved" for x in cats.values()))
try:
    rows = O("data/identity_reviews/t237-first-team-approvals.json")["decisions"]
    print("建队清单逐条过", len({_approved(r, cats)[0] for r in rows}))
except FileNotFoundError:
    print("没有建队清单（只装改名）")
ok, held = nations.senior_approval_records()
print("国家队收", len(ok), "不收", len(held), held[:2] if isinstance(held, list) else "")
print("国家和足联那张表读得进", bool(load_geography()))
