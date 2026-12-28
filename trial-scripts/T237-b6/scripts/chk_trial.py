"""试装文件过程序自己的检查（在装好的仓库副本里跑，断网）。用法：PYTHONPATH=<副本>/src python -B chk_trial.py"""
import json
from zucai import nations, stats_identity
from zucai.cloud_identity import validate_global_ids
from zucai.identity_categories import load_categories
from zucai.league_registry import load_registry
from zucai.sources.apif_aliases import validate_approvals
from zucai.sources.apif_identity_guard import load_exclusions
A = json.load(open('data/team_aliases/api_football.json', encoding='utf-8'))
validate_approvals(A, require_metadata=True); validate_global_ids(A, {}); print('接口对照表过')
print('改名收下', len(stats_identity.approved_fd_merges())); print('排除单', len(load_exclusions())); print('类别', len(load_categories(load_registry())))
ok, held = nations.senior_approval_records(); print('国家队收', len(ok), '不收', held)
